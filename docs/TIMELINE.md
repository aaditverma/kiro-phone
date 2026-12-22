# Kiro Phone: timeline

What was decided and built, in order. Phases run one after another, with dates where
they were noted. "Now → next" at the bottom is where things stand.

---

### Phase 0: The idea
- See this Mac's local Kiro chats on a phone. Kiro's mobile app only shows cloud
  sessions, and local chats are files under `~/.kiro/`.
- **Decided:** a small app served from the Mac. Same Wi-Fi first, other networks later.

### Phase 1: Shape of the thing
- Looked at an older remote-control extension as a starting point. Its session reading
  and approvals no longer matched Kiro 1.4.86, so it stayed a reference only.
- **Decided:** a web app (PWA), not an APK. Samsung's Auto Blocker blocks sideloaded
  APKs, and Chrome only installs a PWA full screen over https.

### Phase 2: What "control" means
- Sending prompts from the phone was tabled. Approving commands was kept.
- Kiro has no command or API that answers a chat's Allow prompt. Only a PreToolUse hook
  can gate a command, and a hook can ask or block but never grant. A throwaway probe
  extension confirmed it.
- **Decided:** three states per workspace. Off = viewing only. On = the workspace's
  rules become allow-everything and the hook sends every shell command to the phone.
  Disconnected = everything off. The rules are switched by the server you run, never by
  the Kiro agent.

### Phase 3: Plan for other networks
- **Decided:** Tailscale, for reaching the Mac away from home Wi-Fi and for https.

### Phase 4: UI design
- Dark "Quiet+" mockups. Locked: the footer (Approvals switch and Disconnect, grey when
  off), the approval sheet that slides up, and the project name in the header.

### Phase 5: Viewer (built, live)
- Read-only chat list grouped into Session Folders, Active and Needs you filters, Read
  more/less, and the scroll position kept.

### Phase 6: Approving from the phone (built, live)
- `server.py` and `gate.py`, tested against temp files first. The server runs detached
  and installs the global hook when it starts.
- Found: the hook also gates the agent's own chat while that workspace's approvals are on.

### Phase 7: Per-chat approvals
- The hook's input carries `session_id` and `cwd`, so each command is tied to its chat.
- A waiting command turns that chat amber, and the sheet rises inside that chat. Added
  the Needs you filter. "Working" comes from `session.json` (`status == "in_progress"`).

### Phase 8: Markdown and polish
- Messages showed raw `**` and backticks. Added `mask_ml()`, which keeps line breaks, and
  a small, safe Markdown renderer (bold, italic, code, headings, lists; `snake_case` is
  left alone).

### Phase 9: Every project
- **Decided:** list every project with Kiro chats in a left side menu, one project on
  screen at a time. Only the main workspace could approve then; the rest were view only.
  Grouped by `workspacePaths`; added `/api/projects` and `?project=`.

### Phase 10: Full screen
- Fixed the sheet and footer layout and added the standalone page tags.
- **Decided:** Native Alpha (an open-source Play Store wrapper) gives the full-screen
  feel on Android until https arrives.

### Phase 11: Decisions that shaped the rest
- Prompting from the phone: parked. Kiro has no way to start a turn in a running local
  chat.
- Approvals: the per-command flow stays as it is.
- Notifications: possible through a relay such as ntfy, but tabled.
- The app stands alone: its own folder, its own Kiro workspace and its own repo.

### Phase 12: Approvals per workspace (5 to 7 Dec)
- Moved into its own `~/kiro-phone` workspace.
- **Decided:** other workspaces can ask for approvals, but none permanently. The main
  workspace stays enabled. Any other is enabled from the Mac with
  `approvals enable <name>`, for a week by default, and then lapses. The phone can
  switch an enabled workspace on and off, but it can't enable or extend one.
- Fixed: the footer switch changed the main workspace from any screen. It now belongs to
  the workspace on screen and is greyed out where that workspace is view only.
- Fixed: an unanswered command ran after 60 s (the hook's default timeout), and Kiro's
  memory tool reached the phone as a "command".
- Found: Kiro runs no hooks in an untrusted window and reads trust once per window. So a
  workspace gets allow-everything only after one of its own commands reaches the gate
  ("arming").
- Added: the Mac stays awake while approvals are on, and `approvals link` prints the
  phone link for the current network.
- A Mac restart wiped the first build, which sat in /tmp. It was rebuilt inside
  `~/kiro-phone`, tested and put live on 7 Dec.

### Phase 13: Moving chats between folders (7 Dec)
- Confirmed live: with a workspace switched on, a command waited on the phone and ran
  only after Allow. The memory tool passed straight through.
- Built: press and hold a chat for a "Move to folder" sheet (that project's folders and
  No folder), with Undo. The server rewrites one entry in the Session Folders
  `layout.json` the way the extension saves it, so the extension needed no change.
  Renaming chats was dropped, since Kiro does that.

### Phase 14: Reaching the Mac from anywhere (7 Dec, in progress)
- The phone's own hotspot works: the Mac joins it and the app loads.
- Tailscale is on hold.
- A Cloudflare quick tunnel connected out and served a test page.
- **Decided:** ngrok's free plan for now, Cloudflare with an own domain later (paid).
- **Built:** an access-key wall in front of the app that only guards off-network (tunnel)
  requests — a 48-hour key the Mac generates and the phone types in. Disconnect became a
  logout. A start script is in place.
- **Blocked:** the security software on the Mac it was built on removed ngrok as soon as it was
  downloaded.
- **Worked:** a Cloudflare quick tunnel, end to end: the phone signed in through it with
  the token and the key.
- **Decided (10 Dec):** keep the free quick tunnel running at login, rather than pay for
  a domain for a named tunnel (phase 17).

### Phase 15: On GitHub (7 Dec)
- First commit to a private GitHub repo: the app as it was before the access-key work.
- The code names no project. The main workspace is set in `local.json` on the Mac,
  which git leaves out, and a check before every commit stops private names, addresses
  and keys from going in.
- The README is now a setup guide.
- Second commit: the access key, the tunnel and login-item scripts, and an "away from
  home" section in the README.
- Third commit: the README cut down to the setup steps and their commands, including
  the home Wi-Fi and the phone's hotspot.
- Fourth commit (10 Dec): phone alerts, the server and the quick tunnel started at
  login, the sign-in page, and the quick-tunnel steps in the README.
- 14 Dec: phases 23 to 25 pushed.
- The working notes stay on the Mac. This file is the clean copy of the timeline.

### Phase 16: Phone alerts (7 to 8 Dec)
- Alerts through ntfy, a free push service: the moment a command waits for approval,
  and when a chat finishes, asks something, stops on an error, waits on a laptop prompt
  or goes quiet for 20 minutes. Only for workspaces whose approvals are on. Tapping one
  opens that chat with Allow / Reject up. Alerts never carry the command.
- Found: Python keeps its own list of trusted certificates, so on a network that
  inspects web traffic the alerts failed until the server used the Mac's certificates.
- Checked on the phone: alerts arrive, and a tap opens the chat.

### Phase 17: From any network, for free (10 Dec)
- The server and a Cloudflare quick tunnel start at login, and each restarts itself if
  it stops.
- When the tunnel comes back at a new address, an alert brings it to the phone. A
  sign-in page takes a pasted sign-in link or token, then the access key.
- Alert taps open in Chrome, at the tunnel address while it's up.
- Fixed: the server's connection queue was too short for the app's bursts through the
  tunnel. The key screen now adds the hyphens as you type.
- Checked: shell commands of every kind reach the phone; file changes inside the
  workspace and artifacts don't.

### Phase 18: Making folders from the phone (10 Dec)
- **Built:** a "New folder" row at the end of the Move to folder list. Type a name and the
  chat moves straight into the new folder, in the project on screen. A name the project
  already has, in any capitals, reuses that folder. Undo puts the chat back and removes the
  new folder while it's still empty. The Session Folders extension shows it at once, with no
  change to the extension. Renaming and deleting folders stay in Kiro.

### Phase 19: Can the phone send a prompt? (10 Dec)
- Re-tested the old findings on the installed Kiro: a Kiro extension can now put a prompt
  into an existing local chat. Nothing outside Kiro can, and the Kiro CLI isn't installed.
- A throwaway test extension proved it. A prompt it sent was answered, and the commands that
  prompt ran still came to the phone's approval sheet. A busy chat, or one open in another Kiro
  window, refuses the prompt cleanly. The phone shows the prompt; Agent Focus doesn't.
- **Decided:** prompting only in existing chats that a Kiro window has open, with its own switch
  that works like Approvals. Send is greyed out while a chat is working. 10 a day (raised to
  25 once it was built).
- Write-up with every command and output: `docs/PROMPTING_RESEARCH.md`.

### Phase 20: Sending prompts from the phone (10 Dec)
- **Built:** a message box under an open chat. It sends your text into that chat on the Mac.
  Send is greyed out while the chat is working, so nothing waits in a queue.
- A second footer switch, Prompting, works like Approvals: enabled per workspace from the Mac
  with `prompting enable <name>` for a week by default, switched on and off from the phone,
  greyed out where it isn't enabled, and off whenever Approvals is off or the server restarts.
  The main workspace needs enabling too.
- A small Kiro extension, the bridge, runs in each Kiro window. It talks only to the server on
  the Mac and hands the message to the window that has the chat open. Other windows refuse
  cleanly.
- Notes take the box's place where it can't send: not enabled, Approvals off, the chat not open
  on the Mac, or the day's 25 used. Messages sent this way show "from your phone".

### Phase 21: Anyone can set it up (10 Dec)
- A collaborator pointed out settings that only fit the first Mac. **Decided:** remove them, so
  anyone who pulls the code can set it up, while the first setup keeps working exactly as before.
- **Built:**
  - It runs from any folder. The hook, the scripts, the login items and the bridge all use the
    folder the code is in.
  - `./setup` checks the Mac (Python, Kiro, Session Folders, Chrome) and installs the server's
    login item. `--check` changes nothing.
  - The per-person settings live in `local.json`: the main workspace, the port, and whether
    alert taps open Chrome or the phone's default browser.
  - Without the Session Folders extension, the phone leaves folders out.
  - The side menu notes a Kiro version other than the one last tested.
  - A second server started by hand stops at once and changes nothing. Before, it undid the
    running server's approvals.
  - The tests make their own sign-in token, so they pass on a fresh copy.

### Phase 22: Session Folders in the repo (11 Dec)
- The phone's folder features need the Session Folders add-on in Kiro, which until now lived
  outside the repo. **Decided:** keep the two add-ons separate but in one repo, with Session
  Folders keeping its name, so an existing install and its folders stay exactly where they are.
- **Built:**
  - `session-folders/` holds the add-on. `./setup --folders` builds it without Node.js and
    installs it into Kiro, and does nothing when that version is already installed.
  - Its own tests run on sample chats.
  - A new test has the phone and the add-on work on the same folders file, both ways, so a
    format change on either side gets caught.

### Phase 23: the phone's new look, drafts and screenshots (11 Dec)
- **Decided, from renders:** a calmer look (true black, 16px text, 48px targets, colour only for
  state), with what needs you first on the home screen, and the Approvals and Prompting switches
  moved off the bottom bar into one button at the top.
- **Built:**
  - Home: the workspace's name, "N commands need you" in amber, then each waiting command with a
    countdown and a green tick and red cross that answer it at once. Then what's working, then
    the folders.
  - Each chat shows one status line in its colour instead of tags. A chat Kiro finished stays
    green ("New reply") until it is opened on the phone (`seen.json`).
  - Drafts typed on the phone are kept on the Mac (`drafts.json`) and deleted once sent. The
    message box is violet while a draft waits, and a Drafts filter lists them.
  - The header button shows On, Off or View only and opens that workspace's switches. Log out
    sits in the side menu.
  - The approval sheet names the chat and workspace, shows the whole command, Kiro's own line
    about it, and the time left before it asks on the laptop.
  - A turn's steps fold into one quiet line in the chat view, with no box around it.
  - Screenshots (PNG, JPG, WebP) go with a message. They are saved in the chat's own workspace,
    in `.kiro-phone-uploads/` (which git leaves out), and the message names them.
  - The off-network key box fits narrow phones.
  - The phone can send up to 100 prompts a day (was 25, then 50).
  - The bar at the top of a chat is quieter: a smaller name, Android's back arrow, a blue spinner
    or an amber dot before the status, "Finished just now", and the chat fades out under the
    bar instead of meeting a line.
  - An unanswered command waits 3 minutes for the phone before it asks on the laptop (it was
    1 minute 50). Kiro's own limit on the check went up with it, to 200 seconds, so a command
    still never runs without an answer.
  - An away timer, for when you're out: while it runs, every command waits for the phone until it ends
    (3 hours at most) instead of going to the laptop after 3 minutes. It has its own switch in
    the two-dot sheet, which asks how long when turned on, and shows as a clock by the dots.
    Kiro's own limit on the check is now 3 h 10 min, so it still outlasts every wait.
  - The sheet's switches are smaller, and its rows are evenly spaced.
  - Sending pictures copes with a shaky connection: the page keeps its own copy of each picture,
    and a dropped upload is tried once more.
  - Code blocks in a chat wrap instead of scrolling sideways, and each has a copy button, so a
    prompt meant for another chat can be copied in one tap.
  - A waiting command's card on the home screen is the same height as a chat card: the chat's
    name is cut short to fit, and the tick and the cross are as big as the card allows.
  - A chat's pictures and write-ups open on the phone. Each shows as a card under the message
    that made it instead of a line of code. A tap opens it full screen, with zoom, a swipe to the
    chat's other pictures, and Save (drawings as PNGs). A picture button in the chat's top bar
    lists everything the chat made. The server hands over only what Kiro's own records list for
    a chat the phone can see, and a drawing opened by itself can't run anything.

### Phase 24: staying reachable while away (12 Dec)
- **Why:** the away address died overnight twice. Kiro Phone kept the Mac awake only while
  approvals were on, so the Mac fell asleep an hour after it was last used, and Cloudflare drops
  a free tunnel that has been offline for about 15 minutes.
- **Built:**
  - The Mac stays awake whenever Kiro Phone runs, approvals on or off. The screen still turns
    off, and closing the lid still sleeps it.
  - When Cloudflare no longer knows the tunnel, Kiro Phone restarts it once the Mac has been
    awake for a minute, and the new address comes to the phone as an alert. A lost connection on
    its own, such as a short power cut, is left to come back with the same address.

### Phase 25: Stop and Restore from the phone (13 Dec)
- **Built:**
  - A Stop button on a working chat: on its card on the home screen, and in the chat, where the
    round button turns into Stop while Kiro works.
  - Press and hold one of your messages for Copy and Restore. Restore takes the chat back to that
    message, as Restore does on the laptop, and stops the turn first if Kiro is working.
  - Both go through the bridge extension in the Kiro window that has the chat open, so they need
    Prompting on and the bridge from 13 Dec.
  - A chat restored on the laptop looks the same on the phone, and an alert says it was restored.
  - A message for a chat that no Kiro window has open: a window on that chat's own folder opens it
    first, then sends the message.
### Phase 26: "Sent to laptop" (14 Dec)
- **Why:** when nobody answered on the phone in 3 minutes, the command asked on the laptop, but
  the phone only showed Kiro's amber prompt title, so it looked like something the phone could
  still answer.
- **Built:**
  - The chat moves to its own rose section, "On the laptop", after Needs you, with "Sent to
    laptop · approve it at the Mac". Needs you no longer counts it.
  - Inside the chat, a row shows the command that went to the Mac and why, and turns grey once
    it's answered there.
  - If the chat is open on the phone when its command goes, a note says so.

### Phase 27: "Interrupted" (14 Dec)
- **Why:** chats that lapsed mid-turn, usually on a bad connection, showed on the phone as
  ordinary finished chats, and the alert called them "Stopped", which is the word for a Stop you
  pressed.
- **Built:**
  - A red "Interrupted" section right after Needs you, a red line on the chat, and the count first
    under the workspace's name. It stays red until the chat runs again (until 15 Dec, opening it
    on the phone cleared it too).
  - Inside the chat, a red note with a Resume button that sends "resume" (Continue until 15 Dec).
  - The alert says "Interrupted. Tap to open it." with a warning sign. Kiro records a Stop and a
    failed turn differently, so the two are never mixed up.
  - Drafts: a chat with only pictures waiting counts as a draft; the message box hides its scroll
    bar.

### Phase 28: other workspaces' news in the side menu (15 Dec)
- The side menu lists the other workspaces' interrupted chats and new replies at the top, newest
  first, and a tap opens the chat. Their workspaces' dots turn red or green, and the menu button gets
  a green dot while one is there.

### Phase 29: copying Kiro's replies (15 Dec)
- Holding Kiro's reply opens the same bar as holding your own message, with Copy only, and Copy
  takes the whole reply. A tap on a held message, Kiro's or yours, lets it go, and only one message
  is ringed at a time.

### Phase 30: documents and voice in the message box (17 Dec)
- A paperclip inside the message box opens Document, Photos and Camera. PDF, Word and text files go
  with a message, and the Mac saves a text copy of each PDF and Word file for Kiro, made with
  macOS's own tools; a scanned page is saved as a picture.
- With nothing to send, the round button is the mic: hold it and talk, let go and the words wait in
  the box to be checked and sent. Slide left to cancel, up to lock. It's blue while it listens, not
  red, which means Interrupted. Only on the tunnel's https address, where Chrome allows the mic.
- Approve all: while two or more commands wait, the Needs you line has an amber "Approve all" in
  the Needs you chip's font, with no background. One tap allows the commands it showed; one that
  arrives meanwhile keeps waiting. (A first version had to be held until it filled; one tap was
  cleaner.)
- Skills: type / first in the message box and the chat's skills pop up by name, as in Kiro on the
  laptop; a tap puts /name in the box, and the chat runs the skill as usual.

### Phase 31: Kiro quitting mid-turn, and two fixes from the review (17 to 18 Dec)
- **Why:** when the Kiro app quit while a chat was working, Kiro left that chat marked as running.
  The reopened Kiro showed it idle, but the phone showed it as Working for ever, with Send greyed
  and no Resume.
- **Built:** a chat that hasn't changed since Kiro last started, or with Kiro not running, shows as
  Interrupted with Resume, and alerts once. When the chat runs again it's Working as usual.
- Alerts on a network that inspects web traffic no longer trust certificates the Mac is set never
  to trust.
- The README's tunnel step gets a fixed cloudflared version and checks its checksum before
  unpacking it.
- On the home screen the chips rise into the header as you scroll, between ☰ and the dots, so
  only one row stays on top (the 11 Dec header proposal's option A).
- The Mac's battery shows on the side menu's Projects line, and an alert comes at 20% and 10% on
  battery. It was drawn on the home screen first, but that line is full enough already.

### Phase 32: pin and archive on the phone (21 Dec)
- **Why:** fewer chats to look past. Agent Focus pins chats on the laptop; the phone had no way to.
- **Built:** hold a chat for Pin Session or Archive Session, and a folder's name for Archive Folder.
  Pinned chats sit above the folders, archived ones in Archived at the end, and Unarchive brings a
  chat or a whole folder back where it was. Kept on the Mac for the phone only, so the laptop's
  folders and pins don't change.
- With the Mac's sleep switched off by an admin (`sudo pmset -a disablesleep 1`), a closed lid no
  longer sleeps it, so Kiro Phone replaces a dropped tunnel with the lid closed too (22 Dec).

### Now → next
- **Now:** viewing, per-workspace approvals (also from the home list), moving chats, making
  folders, phone alerts, drafts, sending prompts with screenshots, documents or your voice, and
  stopping and restoring chats work on the home Wi-Fi, on the phone's hotspot and, through the
  quick tunnel, from any network.
  Anyone can set it up on their own Mac with `./setup`, and add folders with `./setup --folders`.
- **Next:** accepting Kiro's file-change reviews from the phone.
- **Later:** new chats from the phone.
