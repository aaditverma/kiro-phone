# Kiro Phone: features

What's built, what's next, and what's waiting on a decision. When a feature changes state, move
its row and its entry, and update the date. Items keep their numbers. How each part came about is
in [TIMELINE.md](TIMELINE.md).

| # | Feature | State | Date |
|---|---|---|---|
| 1 | Accept or reject Kiro's file reviews from the phone | Next | 10 Dec |
| 2 | PDFs and other documents with a message | Next | 11 Dec |
| 3 | Every approval on the phone, not just commands | Needs your decision | 7 Dec |
| 4 | A way to stop things from the phone | Tabled | 11 Dec |
| 5 | A licence for the code | Tabled | 11 Dec |
| 6 | New chats from the phone | Later | 11 Dec |
| 37 | The chips slide up into the header as you scroll | Later | 11 Dec |
| 7 | Tailscale instead of a tunnel | On hold | 7 Dec |
| 8 | Home screen: what needs you first | Built | 11 Dec |
| 9 | Chats in your folders, with filters | Built | by 5 Dec |
| 10 | Chat view with formatted messages | Built | by 5 Dec |
| 11 | Every workspace in the side menu | Built | by 5 Dec |
| 12 | "New reply" until you open it | Built | 11 Dec |
| 13 | Allow or Reject a command | Built | by 5 Dec |
| 14 | Approvals per workspace | Built | 7 Dec |
| 15 | Mac stays awake while approvals are on | Built | 7 Dec |
| 16 | Unanswered commands wait; the memory tool isn't a command | Built | 7 Dec |
| 17 | Move a chat to another folder | Built | 7 Dec |
| 18 | Make a folder from the phone | Built | 10 Dec |
| 19 | The Session Folders add-on, in the repo | Built | 11 Dec |
| 20 | Send a message to a chat | Built | 10 Dec |
| 21 | Drafts kept on the Mac | Built | 11 Dec |
| 22 | Screenshots with a message | Built | 11 Dec |
| 23 | Phone alerts | Built | 7 Dec |
| 24 | Home Wi-Fi and your phone's hotspot | Built | 7 Dec |
| 25 | Away from home, through a free tunnel | Built | 10 Dec |
| 26 | Access key for away from home | Built | 7 Dec |
| 27 | Log out | Built | 7 Dec |
| 28 | Starts at login, restarts itself | Built | 10 Dec |
| 29 | Anyone can set it up | Built | 11 Dec |
| 30 | On GitHub, checked before each commit | Built | 7 Dec |
| 36 | Home header: two dots, the chips stay at the top | Built | 11 Dec |
| 38 | Pictures and write-ups from a chat, opened on the phone | Built | 11 Dec |
| 31 | Renaming chats from the phone | Not doing | 7 Dec |
| 32 | Allow / Reject on the alert itself | Not doing | 7 Dec |
| 33 | ngrok for the tunnel on this Mac | Not doing | 7 Dec |
| 34 | A named tunnel, or a GitHub pointer page | Not doing | 10 Dec |
| 35 | Approval shortcuts | Not doing | by 7 Dec |

## Next

### 1. Accept or reject Kiro's file reviews from the phone (since 10 Dec)
- **Now:** in Supervised mode Kiro pauses a chat after it changes files and shows "Review changes"
  on the laptop. Nothing reaches the phone, so the chat waits until you're back at the Mac.
- **The plan:** the phone shows "Review N files" with the file names, and Accept all and Reject
  all. A Kiro add-on runs Kiro's own Accept all or Reject all for that chat. All files at once at
  first, with no diff view.
- **First:** check how Kiro records a finished review, and that an add-on can accept for one chat.
- **Meanwhile:** Autopilot ("Accept file changes") in chats you leave running skips the review.

### 2. PDFs and other documents with a message (since 11 Dec)
- **Now:** screenshots go with a message (22); PDFs don't.
- **Next:** the + button takes PDFs too, saved and named the same way. First check that a chat
  can read a PDF it's given.

## Needs your decision

### 3. Every approval on the phone, not just commands (since 7 Dec)
- **Now:** only shell commands come to the phone. While a workspace's approvals are on, two kinds
  of approval still ask on the laptop: file changes outside that workspace's folder, and changes
  to Kiro's own agent, hook, power and workflow files.
- **Choice 1:** A (recommended): turn those down at once, and the phone shows "Turned down". B:
  answer them from the phone through an add-on, not proven to work yet.
- **Choice 2:** file changes inside the workspace: keep running without asking (recommended),
  send every change to the phone, or ask only where your normal Kiro rules would.
- **To go ahead:** reply with your picks, for example "A, keep", and "build it".

## Tabled

### 4. A way to stop things from the phone (11 Dec)
- **You asked:** "should we also have a kill server option?", then "I'll come back to this table
  it".
- **Why not a plain kill switch:** the Mac starts the server again within about 10 seconds, which
  only switches approvals off. It doesn't stop the chats. If the server stayed down, the phone
  couldn't reach the Mac or bring it back.
- **Options for when you come back to it:**
  - a (recommended): stop one chat by blocking every step it tries, commands and file changes,
    until you unblock it. A step already running finishes first.
  - b: hand everything back to the laptop: every workspace's approvals off in one tap, as
    Disconnect did before 7 Dec. This is also the logout choice parked on 7 Dec.
  - c: cut off access from other networks until you're back at the Mac. Home Wi-Fi keeps working.
- Kiro has no Stop for a chat. If it adds one, the phone gets a Stop button.

### 5. A licence for the code (11 Dec)
- The repo has none, and the Session Folders add-on says UNLICENSED. You said: "well look at
  license later still refining this for now".

## Later

### 6. New chats from the phone (11 Dec)
- Messages only go to chats a Kiro window has open. Starting a new chat isn't looked into yet.

### 37. The chips slide up into the header as you scroll (11 Dec)
- Option A of the header proposal: as you scroll, the name fades and the four chips shrink and
  slide in between ☰ and the dots, so only one row stays on top. You said: "lets do B simpler
  scroll and if wanna explore the other scroll well do that later on". B is built (36).

## On hold

### 7. Tailscale instead of a tunnel (7 Dec)
- A private network between the phone and the Mac, with no public address. It needs an admin
  install on the Mac, so it's on hold; the free tunnel (25) covers away from home.

## Built

**Seeing your chats**
- **8. Home screen: what needs you first (11 Dec).** The workspace's name, "N commands need you"
  in amber, then each waiting command with a countdown and a tick and a cross that answer it at
  once. Then what's working, then your folders. Being refined from your screenshots.
- **9. Chats in your folders (by 5 Dec; new look 11 Dec).** Grouped into your Session Folders,
  with filters All, Active, Needs you and Drafts. Each chat has one status line in its colour.
- **10. Chat view (by 5 Dec; steps folded and a cleaner top bar 11 Dec).** Messages with bold,
  code and lists, and Read more on long ones. A turn's steps fold into one line you can open.
  The bar at the top is version A of the 11 Dec proposal: a 17 px name, Android's ← arrow, a
  blue spinner or an amber dot before the status, "Finished just now" and then "Finished 4 min
  ago", and the chat fading out under the bar instead of a line. The two dots on the right are
  the home header's (36).
- **11. Every workspace in the side menu (by 5 Dec).** Tap ☰ or swipe from the left edge. Each
  workspace shows its chats, its days left, and On, Off or View only.
- **12. "New reply" (11 Dec).** A chat Kiro finished stays green until you open it on the phone.
- **38. A chat's pictures and write-ups (11 Dec; you picked A with B).** Never inside a message
  ("i dont need svgs to appear like in chat directly"). A card under the message that made one,
  with a small preview and its name. Tap it for full screen: pinch or double-tap to zoom, swipe
  for the chat's other pictures, swipe down or Android's back to close, and Save (a drawing as a
  PNG, so it opens in your gallery). Write-ups open as a page, with their tables. The picture
  button in a chat's top bar shows how many it made and lists them all, newest first.
- **36. Home header (11 Dec).** The workspace button is the same size as ☰, with two dots and no
  words: Approvals on the left, Prompting on the right. Green when on, a grey ring when off, a
  faint ring when the Mac hasn't enabled it. Tapping it opens the same switches, which have the
  same dots beside them. The workspace's name sits right under the buttons, the chips are
  centred, and they stay at the top as you scroll. Once the big name scrolls away, it shows small
  next to ☰ with what needs you.

**Approving**
- **13. Allow or Reject a command (by 5 Dec; fuller sheet 11 Dec; 3 minutes 11 Dec).** The sheet
  rises inside the chat with the whole command, which chat and workspace it's from, Kiro's note
  about it, and the time left before it asks on the laptop: 3 minutes (it was 1 minute 50).
- **14. Approvals per workspace (7 Dec).** The main workspace is always enabled; others for 7 days
  at a time with `approvals enable <name>` on the Mac. Switch each one on or off from the button
  at the top (36).
- **15. Mac stays awake while approvals are on (7 Dec).** Closing the lid still sleeps it.
- **16. Fixes (7 Dec).** An unanswered command no longer runs after 60 seconds, and Kiro's memory
  tool no longer shows up as a command.

**Folders**
- **17. Move a chat to another folder (7 Dec).** Press and hold a chat, pick a folder; Undo puts it
  back.
- **18. Make a folder from the phone (10 Dec).** "+ New folder" at the end of that list. Renaming
  and deleting folders stay in Kiro.
- **19. The Session Folders add-on, in the repo (11 Dec).** `./setup --folders` installs it.

**Talking to chats**
- **20. Send a message to a chat (10 Dec; 100 a day from 11 Dec).** A message box under an open
  chat, with a Prompting switch per workspace, enabled on the Mac with `prompting enable <name>`.
  Only in chats a Kiro window has open, while the chat isn't working and its approvals are on.
- **21. Drafts kept on the Mac (11 Dec).** What you type waits on the Mac until you send it, and a
  Drafts filter lists the chats that have one.
- **22. Screenshots with a message (11 Dec).** Up to 3 PNG, JPG or WebP files, saved in the chat's
  workspace and named in the message. Not yet tried with Native Alpha's file picker.

**Alerts**
- **23. Phone alerts (7 Dec; checked on the phone 8 Dec).** Through ntfy, the moment a command
  waits, and when a chat finishes, asks you something, stops on an error, waits on a laptop
  prompt or goes quiet for 20 minutes. Tapping one opens the chat in Chrome. Alerts never carry
  the command.

**Reaching the Mac**
- **24. Home Wi-Fi and your phone's hotspot (home Wi-Fi by 5 Dec; hotspot 7 Dec).** Sign in once
  per address from the QR code (`approvals link`).
- **25. Away from home, through a free tunnel (10 Dec).** A Cloudflare quick tunnel that starts at
  login. When its address changes, an alert brings the new one, and the sign-in page takes your
  saved link.
- **26. Access key (7 Dec; hyphens as you type 10 Dec).** Off your home network the phone asks for
  a 48-hour key, made on the Mac with `approvals key`.
- **27. Log out (7 Dec; in the side menu 11 Dec).** Away from home, it takes the phone back to the
  key screen. Approvals stay as they are.

**Setting up**
- **28. Starts at login, restarts itself (10 Dec).** The server and the tunnel start when you log
  in, and start again if they stop.
- **29. Anyone can set it up (11 Dec).** Any folder, `./setup`, settings in `local.json`, folders
  optional. The side menu notes a Kiro version it hasn't been tested with.
- **30. On GitHub (7 Dec).** A private repo. A check before every commit stops private names,
  addresses and keys from going in.

## Not doing

- **31. Renaming chats from the phone (7 Dec).** You rename them in Kiro.
- **32. Allow / Reject on the alert itself (7 Dec).** Tapping the alert opens the chat with Allow
  and Reject up instead, so the push service never handles an approval.
- **33. ngrok for the tunnel on this Mac (7 Dec).** The Mac's security software deletes it.
- **34. A named tunnel, or a GitHub pointer page (10 Dec).** The free quick tunnel was chosen
  instead. A named tunnel, about $11 a year for a domain, stays the fallback.
- **35. Approval shortcuts (by 7 Dec).** Sending only unexpected commands to the phone, "Allow all
  from this chat", a strict mode, and blocking everything when the gate fails: all declined.
