# Kiro Phone: features

What's built, what's next, and what's waiting on a decision. When a feature changes state, move
its row and its entry, and update the date. Items keep their numbers. How each part came about is
in [TIMELINE.md](TIMELINE.md).

| # | Feature | State | Date |
|---|---|---|---|
| 1 | Accept or reject Kiro's file reviews from the phone | Next | 10 Dec |
| 3 | Every approval on the phone, not just commands | Tabled | 18 Dec |
| 5 | A licence for the code | Tabled | 11 Dec |
| 54 | Light mode | Tabled | 23 Dec |
| 6 | New chats from the phone | Later | 11 Dec |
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
| 37 | The chips slide up into the header as you scroll | Built | 18 Dec |
| 47 | Skills from the message box, as in Kiro's / list | Built | 17 Dec |
| 48 | The Mac's battery in the side menu, and an alert when it runs low | Built | 18 Dec |
| 49 | Pin and archive chats, and archive whole folders, on the phone | Built | 21 Dec |
| 51 | Signing in away from home with an authenticator code; the access key lasts a week | Built | 22 Dec |
| 52 | Kiro's ghost in the small moments: empty screens, the Mac out of reach, and more | Built | 23 Dec |
| 53 | A Settings screen on the phone | Built | 24 Dec |
| 31 | Renaming chats from the phone | Not doing | 7 Dec |
| 32 | Allow / Reject on the alert itself | Not doing | 7 Dec |
| 33 | ngrok for the tunnel | Not doing | 7 Dec |
| 34 | A named tunnel, or a GitHub pointer page | Not doing | 10 Dec |
| 35 | Approval shortcuts | Not doing | by 7 Dec |
| 50 | Laptop chat-box drafts on the phone | Not doing | 22 Dec |

## Next

### 1. Accept or reject Kiro's file reviews from the phone (since 10 Dec)
- **Now:** in Supervised mode Kiro pauses a chat after it changes files and shows "Review changes"
  on the laptop. Nothing reaches the phone, so the chat waits until you're back at the Mac.
- **The plan:** the phone shows "Review N files" with the file names, and Accept all and Reject
  all. A Kiro add-on runs Kiro's own Accept all or Reject all for that chat. All files at once at
  first, with no diff view.
- **First:** check how Kiro records a finished review, and that an add-on can accept for one chat.
- **Meanwhile:** Autopilot ("Accept file changes") in chats you leave running skips the review.

## Tabled

### 54. Light mode (23 Dec; tabled 23 Dec)
- A light theme, with Settings' Theme row (Dark, Light, Match phone). Rendered with Settings (53):
  a first colour swap shows the home screen, with spots still to fix (the Stop button on a
  Working card nearly disappears). He tabled it to do on its own, apart from Settings.

### 3. Every approval on the phone, not just commands (7 Dec; tabled 18 Dec)
- **Now:** only shell commands come to the phone. While a workspace's approvals are on, a few
  kinds of prompt still ask on the laptop: reading or listing files outside the workspace,
  fetching a web page, loading a skill, and changes to Kiro's own agent, hook, power and workflow
  files (18 such prompts in the week to 17 Dec).
- **Options when it comes back:** A: turn those down at once, and the phone shows "Turned down"
  (it would turn down loading a skill too, so skills would stop working in a chat). B: answer them
  from the phone through an add-on, not proven to work yet. Or keep them on the laptop.
- **Tabled** until the other open items are settled.

### 5. A licence for the code (11 Dec)
- The repo has none yet, and the Session Folders add-on says UNLICENSED. Left until the app
  settles.

## Later

### 6. New chats from the phone (11 Dec)
- Messages only go to existing chats, in a workspace a Kiro window has open. Starting a new chat
  isn't looked into yet.

## On hold

### 7. Tailscale instead of a tunnel (7 Dec)
- A private network between the phone and the Mac, with no public address. It needs an admin
  install on the Mac, so it's on hold; the free tunnel (25) covers away from home.

### 40. A cleaner Needs you card, with a draining bar (12 Dec)
- **Why:** the first Needs you card felt too big and too loud: a tall card with an amber edge and
  amber all over.
- **Where it got to:** a grey card as tall as a chat card, light ✓ and ✕ circles, and a thin amber
  bar that drains as the time runs out. The pick then: only the bar and the countdown amber, with
  the bar on the left edge.
- **On hold:** waiting for a fuller redesign of the home list, to be merged with it. The bar needs
  the server to send each command's full wait, so building it restarts the server once.
- **Done meanwhile (12 Dec):** the size. The card is as tall as a chat card, with the name cut
  short to fit, and ✓ and ✕ as big as the card allows without making it taller. See 8.

## Built

**Seeing your chats**
- **8. Home screen: what needs you first (11 Dec).** The workspace's name, "N commands need you"
  in amber, then each waiting command with a countdown and a tick and a cross that answer it at
  once. Then what's working, then your folders. Since 12 Dec a waiting command's card is the
  same height as a chat card: the chat's name, cut with … when needed, and the time left on the
  top line, the command under them, and ✓ and ✕ on the right as big as the card allows without
  making it taller. The draining bar and the colour ideas wait for the full redesign (40). Since
  17 Dec, while two or more commands wait, the Needs you line has an amber "Approve all" in the
  Needs you chip's font, with no background behind it. One tap allows the commands it showed
  when your finger went down; one that arrives meanwhile keeps waiting for its own ✓.
- **9. Chats in your folders (by 5 Dec; new look 11 Dec).** Grouped into your Session Folders,
  with filters All, Active, Needs you and Drafts. Each chat has one status line in its colour.
- **10. Chat view (by 5 Dec; steps folded and a cleaner top bar 11 Dec).** Messages with bold,
  code and lists, and Read more on long ones. A turn's steps fold into one line you can open.
  Code blocks wrap instead of scrolling sideways, and a copy button in their corner copies one
  in a tap, on home Wi-Fi and through the tunnel (12 Dec).
  The bar at the top is version A of the 11 Dec proposal: a 17 px name, Android's ← arrow, a
  blue spinner or an amber dot before the status, "Finished just now" and then "Finished 4 min
  ago", and the chat fading out under the bar instead of a line. The two dots on the right are
  the home header's (36).
- **11. Every workspace in the side menu (by 5 Dec).** Tap ☰ or swipe from the left edge. Each
  workspace shows its chats, its days left, and On, Off or View only.
- **12. "New reply" (11 Dec).** A chat Kiro finished stays green until you open it on the phone.
  Since 22 Dec only a page in front counts: a tab in the background stops asking for the chat it
  has open. Before, a tab left on a chat (an alert's tap opens a new tab) kept asking every 3
  seconds, and the Mac counted that as you opening it, so the reply never turned green.
- **38. A chat's pictures and write-ups (11 Dec).** Never inside a message. A card under the
  message that made one, with a small preview and its name. Tap it for full screen: pinch or
  double-tap to zoom, swipe for the chat's other pictures, swipe down or Android's back to close,
  and Save (a drawing as a PNG, so it opens in your gallery). Write-ups open as a page, with their
  tables. The picture button in a chat's top bar shows how many it made and lists them all,
  newest first.
- **36. Home header (11 Dec).** The workspace button is the same size as ☰, with two dots and no
  words: Approvals on the left, Prompting on the right. Green when on, a grey ring when off, a
  faint ring when the Mac hasn't enabled it. Tapping it opens the same switches, which have the
  same dots beside them; since 12 Dec they're smaller (40 x 24 px, were 52 x 32, with the same
  tap area), their knob is one size on and off, and the rows are evenly spaced. The workspace's
  name sits right under the buttons and the chips are centred; as you scroll, the chips rise
  into the header (37).
- **37. The chips rise into the header as you scroll (18 Dec; proposed 11 Dec).** As the list
  scrolls, the big name fades and the four chips rise with it, shrinking as they go, until they
  sit in one row between ☰ and the dots. It follows your finger both ways. In the small chips a
  count shows only when it's above 0, and the amber Needs you chip says what needs you. Each
  keeps a 48 px tall tap area. The row never covers ☰ or the dots; on a phone too narrow for it,
  it scrolls sideways.

**Approving**
- **13. Allow or Reject a command (by 5 Dec; fuller sheet 11 Dec; 3 minutes 11 Dec).** The sheet
  rises inside the chat with the whole command, which chat and workspace it's from, Kiro's note
  about it, and the time left before it asks on the laptop: 3 minutes (it was 1 minute 50).
- **14. Approvals per workspace (7 Dec).** The main workspace is always enabled; others for 7 days
  at a time with `approvals enable <name>` on the Mac. Switch each one on or off from the button
  at the top (36).
- **15. Mac stays awake while Kiro Phone runs (7 Dec; approvals on or off since 12 Dec).** The
  screen still turns off, and closing the lid still sleeps it, unless an admin has switched sleep
  off (`sudo pmset -a disablesleep 1`). Since 22 Dec, with sleep off, a tunnel Cloudflare dropped
  is replaced with the lid closed too.
- **16. Fixes (7 Dec).** An unanswered command no longer runs after 60 seconds, and Kiro's memory
  tool no longer shows up as a command.
- **39. Away timer (12 Dec).** For when you're out: the Away row in the
  two-dot sheet starts a timer for every workspace (30 min, 1 h, 1 h 30, 2 h or 3 h). While it
  runs, a command waits for the phone until it ends instead of 3 minutes (3 minutes at least),
  including one already waiting. Allow and Reject work as always. Since 12 Dec the row has a
  switch like the other two: turning it on shows the lengths, and picking one starts it. While it
  runs the row shows when it ends, with +30 min and +1 h, and turning the switch off stops it. A
  clock sits by the two dots and "Away until 12:24" under the home screen's name. When it ends or you stop it, a command that has had its 3 minutes asks on the
  laptop. It runs on the Mac, so it keeps going while the phone has no signal; a server restart
  ends it.
- **43. "Sent to laptop" (14 Dec).** When nobody answers on the phone in time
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
  without the command.
- **44. "Interrupted" (14 Dec).** When Kiro gives up
  on a chat mid-turn (its red dot on the laptop, often a lost connection), the chat moves to a red
  (`#FF6B6B`) section, "Interrupted", right after Needs you, and its line reads "Interrupted · "
  and its last words. The summary under the workspace's name starts with "1 interrupted". It
  stays red until the chat runs again, even after you open it on the phone (15 Dec). Inside the chat
  the line under the title says "Interrupted 3 hours ago", and a red note at the end says "Kiro
  stopped before it was done." with a Resume button, which sends "resume" into the chat (one
  prompt; only where the message box can send). The phone alert says "Interrupted. Tap to open
  it." with a warning sign. A Stop never shows as Interrupted: Kiro records the two endings
  differently ("cancelled" and "error"). The first time it ran, chats interrupted more than a day
  earlier counted as already seen, so nothing old turned red. Since 17 Dec a chat Kiro was working
  on when the Kiro app quit (Cmd+Q, a crash or an update) shows as Interrupted too, with the same
  alert, instead of Working for ever with Send greyed: Kiro leaves such a chat marked as running,
  so the phone checks whether the chat has changed since Kiro last started. A Kiro window reloaded
  on its own isn't caught this way. Since 22 Dec such a chat stays Interrupted once Kiro reopens
  it: Kiro then closes the turn itself as "cancelled" with `boundarySource` "recovered", which the
  phone used to read as a Stop, so the chat dropped out of Interrupted. A turn longer than the
  256 KB of the chat's file the list reads (its start further back) now shows Interrupted on the
  list and in the side menu too, not only inside the chat, and gets its alert. Since 21 Dec the Interrupted line has a red "Resume all", Approve
  all's counterpart in the same shape, while one or more chats are interrupted and Prompting is on in
  that workspace. One tap sends "resume" into each chat the line showed when your finger went down,
  one after another, the way each chat's own Resume would (one prompt each), and the button reads
  "Resuming 2 of 7" meanwhile. A chat that runs again before its turn is left alone. One the Mac
  turns down is skipped, the rest still go, and a note at the end names it and says why. The phone
  sends them itself, so they stop if the phone sleeps partway; tap it again for the rest.
- **45. Other workspaces' new replies, in the side menu (15 Dec).**
  At the top of the side menu: the other workspaces' interrupted chats (red), then their new replies
  (green), newest first, each with its workspace and how long ago; a tap opens the chat in its
  workspace. Their workspaces' dots turn red or green the same way, and the menu button gets a small
  green dot while another workspace has one.

**Folders**
- **17. Move a chat to another folder (7 Dec).** Press and hold a chat, pick a folder; Undo puts it
  back.
- **18. Make a folder from the phone (10 Dec).** "+ New folder" at the end of that list. Renaming
  and deleting folders stay in Kiro.
- **19. The Session Folders add-on, in the repo (11 Dec).** `./setup --folders` installs it.
- **49. Pin and archive, on the phone only (21 Dec).** Hold a chat for Pin Session and Archive
  Session (Unpin Session and Unarchive Session when it is), above Move to folder. Pinned chats get
  a grey Pinned group above your folders; one that waits, works or has a new reply shows there as
  usual, with a small pin. Archived chats leave their folders for a grey Archived group at the very
  end, shut until you open it, and Unarchive Session puts a chat back in its folder. Hold a
  folder's name for Archive Folder, which archives its chats at that moment; in Archived, tap that
  folder for Unarchive Folder, which brings them all back. A chat made in the folder later still
  shows. An archived chat with a command waiting still shows in Needs you, and one that runs again
  leaves the archive by itself. A chat is pinned or archived, never both. Kept on the Mac in a file
  only the phone uses, so Agent Focus and Session Folders on the laptop don't change, and it's the
  same on home Wi-Fi, through the tunnel and in both phone apps. Without Session Folders, a hold
  offers Pin and Archive only.
- **51. An authenticator code when you have no access key (22 Dec).** Away from home, when the
  tunnel moves and you have no key, a 6-digit code from an authenticator app gets you in. Set it
  up once at the Mac with `approvals authenticator` (a setup key typed into the app, then one of
  its codes to confirm it); `approvals authenticator off` removes it. The key screen looks as it
  always did: you type the code where the key goes, and nothing on the screen says codes work. A
  right code signs you in and shows a new access key once, with Copy key, so the next new address
  needs no code. Each code works once, a code 30 seconds either side of the Mac's clock counts,
  and 5 wrong codes in a row pause codes for 15 minutes (your key still works meanwhile). A code
  sign-in and a pause each send a phone alert. Codes only work through the tunnel. Kiro's ghost
  checks what you typed (a key or a code, the same either way) after you tap Unlock: a magnifying
  glass, then a thumbs up, a head shake while the box wobbles, or asleep until codes work again.
  A tap skips its pauses, and with reduced motion it holds still. The access key now lasts a week
  instead of 48 hours.
- **52. Kiro's ghost in the small moments (23 Dec; his "free reign").** One set of poses in
  `web/ghost.js`, the key screen's ghost drawn again in that style. Only where you'd otherwise see
  nothing or wait, never on Needs you or an approval:
  - Empty screens: tea on an empty Needs you, a book on an empty Active, a blank sheet and a pencil on
    an empty Drafts, a wave when a workspace has no chats yet. Tap him: Boo!
  - The Mac out of reach for 6 seconds (no answer, or the tunnel's 5xx page): a pill at the bottom,
    the ghost with a torch, "Looking for your Mac…", then "Found it." when it answers. A refusal
    (signed out, locked) doesn't show it.
  - All of today's prompts used: the ghost out of breath beside the note.
  - Resume all with every chat gone: "Resumed all 3 chats" with a thumbs up. Archived: he carries
    it off in a box.
  - Send: a blue arrow lifts off the button once the Mac takes the message.
  - A new tunnel address: on the sign-in page he's moving house with a box.
  - Hidden: tap the workspace's big name five times quickly and he flies across the screen.
  He's hidden from screen readers, every loop keeps its place when the list redraws, and with the
  phone set to reduce motion he holds still. Without `ghost.js` every moment still works, with no
  ghost.
- **53. Settings on the phone (rendered 23 Dec, built 24 Dec).** The side menu's bottom row is Log
  out and Settings side by side, and the "Enable a workspace" line moved into Settings. On the
  Settings screen, kept in each browser (Chrome and Samsung Internet each keep their own):
  - **Look:** Text size (Default, Large, Largest), the whole app's text at once.
  - **Motion:** Animations (Match phone, On, Off; Off holds everything still, the ghost too; On
    moves even when the phone says reduce motion). Kiro's ghost on or off. His outfit, from a
    sheet of six: Classic, Seasonal (a witch hat in late October, a Santa hat until 26 Dec, a party
    hat on 31 Dec and 1 Jan, classic otherwise; the default), Party hat, Shades, Witch hat, Crown.
  - **Feel:** Buzz when you hold (a chat, a message or the mic). Ask before Approve all (off by
    default: on, the first tap says "Tap again" for 3 seconds).
  - **On the Mac:** how to enable a workspace, this address with Copy (through the tunnel), and
    the Mac's Kiro version.
  - Not built yet, from the 23 Dec render: the Theme row (light mode is tabled, 54), and the rows
    that need the server: phone alerts, quiet hours, the key's days left and the authenticator.

**Talking to chats**
- **20. Send a message to a chat (10 Dec; 100 a day from 11 Dec).** A message box under an open
  chat, with a Prompting switch per workspace, enabled on the Mac with `prompting enable <name>`.
  Only in a workspace a Kiro window has open (since 13 Dec that window opens the chat first if it
  isn't open), while the chat isn't working and its approvals are on.
- **4. Stop a chat (13 Dec).** A stop button on a Working chat's card (since 14 Dec its square is
  about 10 px in the 28 px circle, was 4 px), and in the chat the round button
  turns into a grey stop while Kiro works, with the same 10 px square since 14 Dec, was 8 px
  (holding it does nothing). One tap stops it, like
  the laptop's Stop, and the chat then shows "Stopped". It needs Prompting on and the bridge from
  13 Dec in the Kiro window that has the chat open. The 11 Dec ideas for stopping everything at
  once (block every step of a chat, every approval off in one tap, cut off other networks) aren't
  built.
- **41. Restore a chat (13 Dec).** Press and hold one of your messages for Copy and Restore.
  Since 15 Dec holding Kiro's reply offers Copy too, for the whole reply, and tapping a held
  message again lets it go. Restore takes the chat back to before that message, as Restore does
  on the laptop ("Stop and restore?" while Kiro works). A Kiro window that already shows the chat
  only shows the restore properly after you quit and reopen Kiro (Cmd+Q). Same needs as 4.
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
- **2. Documents with a message (17 Dec).** A paperclip inside the message box opens Document,
  Photos and Camera. PDF, Word (.docx, .doc, .rtf) and text files go with a message: 3 files at
  most with pictures, 20 MB each (pictures stay at 10 MB). A document waits as a chip with its kind
  on a grey page ("4 pages · 1.2 MB" for a PDF), and shows in the chat by its name. The Mac saves
  each PDF and Word file with a text copy beside it, made with macOS's own tools, and the message
  names the copy, because Kiro can't open PDF or Word files itself; a PDF page with no text (a
  scan) is saved as a picture. A document waiting counts as a draft ("Draft: 1 file").
- **46. Voice into words (17 Dec).** With nothing to send, the round button is the mic. Hold it
  and talk: the box turns blue (not red, which means Interrupted), with a dot, the time and your
  words as you say them. Let go and the words wait in the box,
  its edge blue, for you to check and send. Slide left to cancel, or up to lock it and talk with
  your hands free, then tap it to finish. A quick tap says "Hold to talk." The phone's own speech
  recognition (Chrome's, the same as voice typing) turns speech into words, two minutes at a time.
  Only on the tunnel's https address: Chrome doesn't let a page use the mic on the home address
  (http), where the round button is a greyed arrow until you type. Not tried yet on the phone
  itself, nor in Native Alpha.
- **47. Skills from the message box (17 Dec; names only).**
  Type / first in the box and the skills that chat can use pop up above it, by name: your own
  (`~/.kiro/skills`) and the workspace's (`.kiro/skills`), five rows, then the list scrolls.
  Typing narrows it, and a tap puts /name and a space in the box, keeping the keyboard up. The
  chat on the Mac runs the skill as when it's typed there: the laptop sends a /skill as the same
  plain words, and the chat loads the skill itself. Skills only; Kiro's own list also has steering
  files, agents and workflows.

**Alerts**
- **23. Phone alerts (7 Dec; checked on the phone 8 Dec).** Through ntfy, the moment a command
  waits, and when a chat finishes, asks you something, stops on an error, waits on a laptop
  prompt or goes quiet for 20 minutes. Tapping one opens the chat in Chrome. Alerts never carry
  the command. On a network that inspects web traffic, alerts use the Mac's own certificates;
  since 18 Dec any the Mac is set never to trust are left out.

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
- **48. The Mac's battery (18 Dec).** On the right of the side menu's Projects line: "Mac 86% · 20 h
  left" with a small battery, grey, amber at 20% or less on battery, and a bolt with "charging" or
  "plugged in" when it's plugged in. Not on the home screen, whose line under the name is full
  enough. An alert comes at 20% and again at 10% while it's on battery, each once until it's been
  plugged in, while some workspace's approvals are on: a Mac that runs out can't be reached. The
  Mac reads it itself with macOS's pmset every 30 seconds; a Mac with no battery shows nothing.

**Setting up**
- **28. Starts at login, restarts itself (10 Dec).** The server and the tunnel start when you log
  in, and start again if they stop.
- **29. Anyone can set it up (11 Dec).** Any folder, `./setup`, settings in `local.json`, folders
  optional. The side menu notes a Kiro version it hasn't been tested with.
- **30. On GitHub (7 Dec).** A check before every commit stops private names, addresses and keys
  from going in.

## Not doing

- **31. Renaming chats from the phone (7 Dec).** You rename them in Kiro.
- **32. Allow / Reject on the alert itself (7 Dec).** Tapping the alert opens the chat with Allow
  and Reject up instead, so the push service never handles an approval.
- **33. ngrok for the tunnel (7 Dec).** Security software on some work Macs deletes it as soon as
  it's downloaded.
- **34. A named tunnel, or a GitHub pointer page (10 Dec).** The free quick tunnel was chosen
  instead. A named tunnel, about $11 a year for a domain, stays the fallback.
- **35. Approval shortcuts (by 7 Dec).** Sending only unexpected commands to the phone, "Allow all
  from this chat", a strict mode, and blocking everything when the gate fails: all declined.
- **50. Laptop chat-box drafts on the phone (21 Dec; dropped 22 Dec).** Kiro keeps what you type in
  a laptop chat box only in the chat panel's memory (Kiro 1.6.42): it is never saved to disk, never
  reaches the part of Kiro the bridge can talk to, and no Kiro command reads it. The only ways in
  would be macOS Accessibility (needs a permission, sees only the chat on screen, breaks with
  updates) or Kiro's debugging port (lets any program on the Mac control Kiro). Both declined.
  Worth looking again if Kiro starts saving drafts.
