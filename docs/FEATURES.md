# Kiro Phone: features

What's built, what's next, and what's waiting on a decision. When a feature changes state, move
its row and its entry, and update the date. Items keep their numbers. How each part came about is
in [TIMELINE.md](TIMELINE.md).

| # | Feature | State | Date |
|---|---|---|---|
| 1 | Accept or reject Kiro's file reviews from the phone | Next | 10 Dec |
| 3 | Every approval on the phone, not just commands | Needs your decision | 7 Dec |
| 5 | A licence for the code | Tabled | 11 Dec |
| 6 | New chats from the phone | Later | 11 Dec |
| 37 | The chips slide up into the header as you scroll | Later | 11 Dec |
| 7 | Tailscale instead of a tunnel | On hold | 7 Dec |
| 40 | A cleaner Needs you card, with a draining bar | On hold | 12 Dec |
| 8 | Home screen: what needs you first | Built | 11 Dec |
| 9 | Chats in your folders, with filters | Built | by 5 Dec |
| 10 | Chat view with formatted messages | Built | by 5 Dec |
| 11 | Every workspace in the side menu | Built | by 5 Dec |
| 12 | "New reply" until you open it | Built | 11 Dec |
| 13 | Allow or Reject a command | Built | by 5 Dec |
| 14 | Approvals per workspace | Built | 7 Dec |
| 15 | Mac stays awake while Kiro Phone runs | Built | 12 Dec |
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
| 39 | An away timer: approvals wait for you until it ends | Built | 12 Dec |
| 4 | Stop a chat from the phone | Built | 13 Dec |
| 41 | Restore a chat from the phone | Built | 13 Dec |
| 42 | A restore on the Mac alerts "Restored", not "Finished" | Built | 13 Dec |
| 43 | "Sent to laptop" when the phone's time runs out | Built | 14 Dec |
| 44 | "Interrupted": a chat Kiro gave up on, in red | Built | 15 Dec |
| 45 | Other workspaces' new replies, in the side menu | Built | 15 Dec |
| 2 | PDFs and other documents with a message | Built | 17 Dec |
| 46 | Voice prompts, after WhatsApp | Built | 17 Dec |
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

### 5. A licence for the code (11 Dec)
- The repo has none, and the Session Folders add-on says UNLICENSED. You said: "well look at
  license later still refining this for now".

## Later

### 6. New chats from the phone (11 Dec)
- Messages only go to existing chats, in a workspace a Kiro window has open. Starting a new chat
  isn't looked into yet.

### 37. The chips slide up into the header as you scroll (11 Dec)
- Option A of the header proposal: as you scroll, the name fades and the four chips shrink and
  slide in between ☰ and the dots, so only one row stays on top. You said: "lets do B simpler
  scroll and if wanna explore the other scroll well do that later on". B is built (36).

## On hold

### 7. Tailscale instead of a tunnel (7 Dec)
- A private network between the phone and the Mac, with no public address. It needs an admin
  install on the Mac, so it's on hold; the free tunnel (25) covers away from home.

### 40. A cleaner Needs you card, with a draining bar (12 Dec)
- **You said:** "the needs you chat notification feels a little too big", then "can you put the
  line drain vertically?", "the full ember coloring feels like it's too much", and asked for a
  version with the bar along the bottom too.
- **Where it got to:** a grey card as tall as a chat card, light ✓ and ✕ circles, and a thin amber
  bar that drains as the time runs out. Every version is compared in
  `backup/mocks/needs-card-compare.svg` (the earlier steps: `needs-card.svg`,
  `needs-card-vertical.svg`, `needs-card-quiet.svg`). Asked to choose, my pick was 1: only the bar
  and the countdown amber, with the bar on the left edge.
- **On hold:** you started a full redesign in another chat ("once that's done we could merge
  ideas"), so this waits and gets merged with it. The bar needs the server to send each
  command's full wait, so building it restarts the server once.
- **Done meanwhile (12 Dec):** the size. The card is as tall as a chat card, with the name cut
  short to fit ("the session name overflows and goes into dots"), and ✓ and ✕ as big as the
  card allows ("take the whole available space just not create more space"). See 8.

## Built

**Seeing your chats**
- **8. Home screen: what needs you first (11 Dec).** The workspace's name, "N commands need you"
  in amber, then each waiting command with a countdown and a tick and a cross that answer it at
  once. Then what's working, then your folders. Since 12 Dec a waiting command's card is the
  same height as a chat card (your idea): the chat's name, cut with … when needed, and the time
  left on the top line, the command under them, and ✓ and ✕ on the right as big as the card
  allows ("take the whole available space just not create more space"). The draining bar and
  the colour ideas wait for the full redesign (40). Since 17 Dec, while two or more commands
  wait, the Needs you line has an amber "Approve all" in the Needs you chip's font, with no
  background behind it. One tap allows the commands it showed when your finger went down; one that arrives
  meanwhile keeps waiting for its own ✓.
- **9. Chats in your folders (by 5 Dec; new look 11 Dec).** Grouped into your Session Folders,
  with filters All, Active, Needs you and Drafts. Each chat has one status line in its colour.
- **10. Chat view (by 5 Dec; steps folded and a cleaner top bar 11 Dec).** Messages with bold,
  code and lists, and Read more on long ones. A turn's steps fold into one line you can open.
  Code blocks wrap instead of scrolling sideways, and a copy button in their corner copies one
  in a tap, on home Wi-Fi and through the tunnel (12 Dec: "i cant scroll to copy it properly").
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
  same dots beside them; since 12 Dec they're smaller (40 x 24 px, were 52 x 32, with the same
  tap area), their knob is one size on and off, and the rows are evenly spaced. The workspace's name sits right under the buttons, the chips are
  centred, and they stay at the top as you scroll. Once the big name scrolls away, it shows small
  next to ☰ with what needs you.

**Approving**
- **13. Allow or Reject a command (by 5 Dec; fuller sheet 11 Dec; 3 minutes 11 Dec).** The sheet
  rises inside the chat with the whole command, which chat and workspace it's from, Kiro's note
  about it, and the time left before it asks on the laptop: 3 minutes (it was 1 minute 50).
- **14. Approvals per workspace (7 Dec).** The main workspace is always enabled; others for 7 days
  at a time with `approvals enable <name>` on the Mac. Switch each one on or off from the button
  at the top (36).
- **15. Mac stays awake while Kiro Phone runs (7 Dec; approvals on or off since 12 Dec).** The
  screen still turns off, and closing the lid still sleeps it.
- **16. Fixes (7 Dec).** An unanswered command no longer runs after 60 seconds, and Kiro's memory
  tool no longer shows up as a command.
- **39. Away timer (12 Dec; "yes this is perfect build it").** For the metro: the Away row in the
  two-dot sheet starts a timer for every workspace (30 min, 1 h, 1 h 30, 2 h or 3 h). While it
  runs, a command waits for the phone until it ends instead of 3 minutes (3 minutes at least),
  including one already waiting. Allow and Reject work as always. Since 12 Dec the row has a
  switch like the other two: turning it on shows the lengths, and picking one starts it. While it
  runs the row shows when it ends, with +30 min and +1 h, and turning the switch off stops it. A
  clock sits by the two dots and "Away until 12:24" under the home screen's name. When it ends or you stop it, a command that has had its 3 minutes asks on the
  laptop. It runs on the Mac, so it keeps going while the phone has no signal; a server restart
  ends it.
- **43. "Sent to laptop" (14 Dec; "rose build it").** When nobody answers on the phone in time
  (3 minutes, or the end of the away timer), or approvals go off while a command waits, the
  command asks on the laptop. The chat then moves to its own rose (`#F778BA`) section, "On the
  laptop", right after Needs you, and its card says "Sent to laptop · approve it at the Mac" with
  a laptop icon. Needs you doesn't count it (the phone can't answer it); Active does, and the
  summary under the workspace's name starts with "1 on the laptop". Inside the chat the line under
  the title says the same, and a rose row shows the command and why it went ("No answer from the
  phone in 3 minutes."). Once it's answered at the Mac the row turns grey, "answered at the Mac",
  and the chat goes back to Working. If the chat is open on the phone when its command goes, a
  rose note says "Sent to laptop. Approve it at the Mac." Only Kiro Phone's own laptop prompts
  count; Kiro's other laptop prompts look as before. After a server restart the row still shows,
  without the command. Renders: `backup/mocks/sent-to-laptop.svg` and
  `backup/mocks/sent-to-laptop-colours.svg`.
- **44. "Interrupted" (14 Dec; "lets go ahead with interrupted / build it").** When Kiro gives up
  on a chat mid-turn (its red dot on the laptop, often a lost connection), the chat moves to a red
  (`#FF6B6B`) section, "Interrupted", right after Needs you, and its line reads "Interrupted · "
  and its last words. The summary under the workspace's name starts with "1 interrupted". It
  stays red until the chat runs again, even after you open it on the phone (15 Dec). Inside the chat
  the line under the title says "Interrupted 3 hours ago", and a red note at the end says "Kiro
  stopped before it was done." with a Resume button, which sends "resume" into the chat (one
  prompt; only where the message box can send). The phone alert says "Interrupted. Tap to open
  it." with a warning sign. A Stop never shows as Interrupted: Kiro records the two endings
  differently ("cancelled" and "error"). The first time it ran, chats interrupted more than a day
  earlier counted as already seen, so nothing old turned red. Renders:
  `backup/mocks/all-states.svg` and `backup/mocks/didnt-finish.svg`.
- **45. Other workspaces' new replies, in the side menu (15 Dec; "let's do the C and the green dot").**
  At the top of the side menu: the other workspaces' interrupted chats (red), then their new replies
  (green), newest first, each with its workspace and how long ago; a tap opens the chat in its
  workspace. Their workspaces' dots turn red or green the same way, and the menu button gets a small
  green dot while another workspace has one. Render: `backup/mocks/drawer-done.svg`.

**Folders**
- **17. Move a chat to another folder (7 Dec).** Press and hold a chat, pick a folder; Undo puts it
  back.
- **18. Make a folder from the phone (10 Dec).** "+ New folder" at the end of that list. Renaming
  and deleting folders stay in Kiro.
- **19. The Session Folders add-on, in the repo (11 Dec).** `./setup --folders` installs it.

**Talking to chats**
- **20. Send a message to a chat (10 Dec; 100 a day from 11 Dec).** A message box under an open
  chat, with a Prompting switch per workspace, enabled on the Mac with `prompting enable <name>`.
  Only in a workspace a Kiro window has open (since 13 Dec that window opens the chat first if it
  isn't open), while the chat isn't working and its approvals are on.
- **4. Stop a chat (13 Dec; you asked 12 Dec: "being able to cancel and restore from phone would
  be quite perfect").** A stop button on a Working chat's card (since 14 Dec its square is about
  10 px in the 28 px circle, was 4 px: "the square gotta be bigger"), and in the chat the round button
  turns into a grey stop while Kiro works, with the same 10 px square since 14 Dec, was 8 px
  (holding it does nothing). One tap stops it, like
  the laptop's Stop, and the chat then shows "Stopped". It needs Prompting on and the bridge from
  13 Dec in the Kiro window that has the chat open. The 11 Dec ideas for stopping everything at
  once (block every step of a chat, every approval off in one tap, cut off other networks) aren't
  built.
- **41. Restore a chat (13 Dec).** Press and hold one of your messages for Copy and Restore.
  Since 15 Dec holding Kiro's reply offers Copy too, for the whole reply ("i can't copy kiro
  responses by long pressing"), and tapping a held message again lets it go. Restore takes the
  chat back to before that message, as Restore does on the laptop ("Stop and restore?" while Kiro
  works). A Kiro window that already shows the chat only shows the restore
  properly after you quit and reopen Kiro (Cmd+Q), which you were okay with. Same needs as 4.
- **42. A restore on the Mac alerts "Restored" (13 Dec).** "Restored on your Mac." instead of
  "Finished", nothing for a restore made from the phone, and a restore never counts as a new
  reply. A chat restored on the laptop looks the same on the phone.
- **21. Drafts kept on the Mac (11 Dec).** What you type waits on the Mac until you send it, and a
  Drafts filter lists the chats that have one. Since 14 Dec a chat with only pictures waiting
  counts as a draft too ("Draft: 1 picture"); those pictures stay on the phone, so closing the app
  drops them. The message box hides its scroll bar and rounds its corners less once it's taller
  than one line, so the text stays inside it.
- **22. Screenshots with a message (11 Dec; steadier 12 Dec).** Up to 3 PNG, JPG or WebP files,
  saved in the chat's workspace and named in the message. Since 12 Dec the page keeps its own copy
  of each picture from the moment it's attached, and an upload whose connection drops is tried once
  more by itself. Not yet tried with Native Alpha's file picker. Since 17 Dec pictures come from the
  paperclip's sheet (2): holding the round button records your voice instead (46).
- **2. Documents with a message (17 Dec; you asked 16 Dec, picked from the renders and said "i like
  the blue let's start implementing").** A paperclip inside the message box opens Document, Photos
  and Camera. PDF, Word (.docx, .doc, .rtf) and text files go with a message: 3 files at most with
  pictures, 20 MB each (pictures stay at 10 MB). A document waits as a chip with its kind on a grey
  page ("4 pages · 1.2 MB" for a PDF), and shows in the chat by its name. The Mac saves each PDF and
  Word file with a text copy beside it, made with macOS's own tools, and the message names the copy,
  because Kiro can't open PDF or Word files itself; a PDF page with no text (a scan) is saved as a
  picture. A document waiting counts as a draft ("Draft: 1 file").
- **46. Voice into words (17 Dec; blue, not red: "red feels wrong because thats for interrupted
  texts").** With nothing to send, the round button is the mic. Hold it and talk: the box turns
  blue, with a dot, the time and your words as you say them. Let go and the words wait in the box,
  its edge blue, for you to check and send. Slide left to cancel, or up to lock it and talk with
  your hands free, then tap it to finish. A quick tap says "Hold to talk." The phone's own speech
  recognition (Chrome's, the same as voice typing) turns speech into words, two minutes at a time.
  Only on the tunnel's https address: Chrome doesn't let a page use the mic on the home address
  (http), where the round button is a greyed arrow until you type. Not tried yet on the phone
  itself, nor in Native Alpha.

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
  saved link. When Cloudflare drops the tunnel, a new one starts by itself (12 Dec).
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
