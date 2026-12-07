# Kiro Phone

See your Mac's Kiro chats on your phone, and allow or reject the shell commands they want to run.

Kiro's own mobile app only shows cloud sessions. Chats in the Kiro IDE on your Mac live in files
under `~/.kiro/`, so Kiro Phone reads those files on the Mac and serves a small web app to your
phone. It uses Python's standard library only, so there is nothing to install. (Kiro feature
request [kirodotdev/Kiro#9460](https://github.com/kirodotdev/Kiro/issues/9460) asks for this in
Kiro itself.)

Built and tested with Kiro 1.4.86 on macOS and an Android phone, on the home Wi-Fi and through a
Cloudflare tunnel over mobile data. An iPhone should work the same way (see step 6) but hasn't been
tried yet.

## How it works

- `server.py` runs on the Mac. It reads Kiro's chat records in `~/.kiro/sessions` (read only) and
  serves the phone app on port 8787. A random token keeps other devices out.
- When it starts, the server installs a global Kiro hook, `~/.kiro/hooks/kiro-phone-gate.json`.
  While any workspace's approvals are on, the hook runs `gate.py` before each of Kiro's tool calls.
  `gate.py` sends each shell command from a workspace whose approvals are on to the server, and the
  command waits until you tap **Allow** or **Reject** on the phone.
- A Kiro hook can ask or block, but it can't approve. So while a workspace's approvals are on, the
  server sets that workspace's Kiro rules (`~/.kiro/workspace-roots/<id>/permissions.yaml`) to
  allow everything, after backing up the real ones. The hook keeps you in control by sending every
  shell command to your phone. Switching approvals off puts the real rules back.
- A command you don't answer within 110 seconds goes to the normal prompt on the laptop. It never
  runs on its own.
- Away from home, a tunnel (Cloudflare or ngrok) carries the phone's requests to the Mac. Anything
  that comes through a tunnel also has to clear a 48-hour access key. On your home network there's
  no key.

## Set it up

You need macOS, the Kiro IDE, Python 3 (`python3` in Terminal) and a phone on the same Wi-Fi as
the Mac. Node.js is only needed for three of the tests.

### 1. Put the code in `~/kiro-phone`

It has to be that exact folder, because the hook runs `$HOME/kiro-phone/gate.py`.

```bash
gh repo clone aaditverma/kiro-phone ~/kiro-phone
```

`git clone <this repo's URL> ~/kiro-phone` works too.

### 2. Optional: pick a main workspace

To have one workspace that's always ready for approvals, create `~/kiro-phone/local.json`:

```json
{"main_workspace": "~/path/to/your/project"}
```

The main workspace never needs enabling and never lapses. It switches to allow-everything as soon
as you turn its approvals on, comes first in the side menu, and is the screen the phone opens on.
Other workspaces are enabled from the Mac for a set time (step 7). Git ignores this file. If it's
missing or can't be read, there's no main workspace, so the phone can do less, never more.

### 3. Start the server

The server runs in the background, separate from Kiro, and keeps running when chats or windows
close.

```bash
python3 -c "import subprocess,os; r=os.path.expanduser('~/kiro-phone'); subprocess.Popen(['python3','-u','server.py'], cwd=r, stdout=open(os.path.join(r,'server.log'),'a'), stderr=subprocess.STDOUT, start_new_session=True)"
```

Check it's up: `curl -s http://127.0.0.1:8787/healthz` prints `ok`.

The first start creates `token` (the phone's sign-in) and `mac-key` (the key the `approvals`
script uses), and installs the hook. The start-up lines, including the phone link with the token,
go to `server.log`, so keep that file private.

### 4. Trust your workspaces in Kiro

Kiro runs no hooks in a window it doesn't trust, so approvals only work in trusted workspaces.
Kiro asks the first time you open a folder. To check later: Cmd+Shift+P → "Workspaces: Manage
Workspace Trust". A window that was already open before you trusted its folder needs Cmd+Shift+P →
"Developer: Reload Window".

### 5. Open it on your phone

```bash
~/kiro-phone/approvals link
```

This prints `http://<the Mac's address>:8787/?token=…` for the network the Mac is on. Open it on
the phone. After that first visit, a cookie keeps you signed in on that address for 30 days, and
the address without `?token=…` works.

The link contains your token, so don't paste it into a chat or a message. To get it onto the phone
without typing it: open it in a private Chrome window on the Mac, right-click the page → "Create QR
code for this page", scan the code with the phone's camera, then close the window.

### 6. Put it on the home screen

- **Android:** Chrome can only add a plain shortcut for an `http://` page. For a full-screen app,
  use Native Alpha from the Play Store: give it the address and turn on its full-screen option.
  Over an `https://` tunnel address, Chrome can install it as an app.
- **iPhone:** open the link in Safari, tap Share → Add to Home Screen, and leave "Open as Web App"
  on. Since iOS 17.2, Safari passes the sign-in to the home-screen app. If the page won't load,
  allow Safari under Settings → Privacy & Security → Local Network. When the 30-day sign-in runs
  out, delete the icon and add it again from a fresh link.

### 7. Let other workspaces ask (optional)

Any workspace other than the main one has to be enabled on the Mac before the phone can switch its
approvals on. It lasts 7 days unless you say otherwise:

```bash
~/kiro-phone/approvals enable my-site            # for 7 days
~/kiro-phone/approvals enable my-site --days 3   # any length up to 30 days
~/kiro-phone/approvals disable my-site           # end it early
~/kiro-phone/approvals status                    # what's enabled, time left, on or off
```

- Use the name the side menu shows. Run `enable` from inside a workspace's folder and you can leave
  the name out.
- Enabling switches nothing on. The switch on that workspace's screen on the phone does.
- Running `enable` again starts a fresh period. When the time runs out, that workspace's approvals
  switch off, its own rules come back, and the phone shows View only again.
- The phone can't enable or extend a workspace: the script uses `mac-key`, which never leaves the
  Mac.

## Reach it away from home

On your home Wi-Fi the phone talks to the Mac directly. Away from home it needs a tunnel: a small
program on the Mac that connects out to a service such as Cloudflare or ngrok, which gives you an
`https://` address for the phone. Check your company's rules before you run a tunnel on a work
computer: some security software deletes tunnel programs on sight.

Never open port 8787 to the internet instead. While approvals are on, the phone approves commands
on your Mac.

### The access key

Anything that comes through a tunnel has to clear a second lock, a 48-hour access key. Requests on
your home network never see it.

```bash
~/kiro-phone/approvals key      # make a key; the previous one stops working at once
~/kiro-phone/approvals status   # the last line says whether a key is active and how long it has left
```

Make one before you leave the Mac. On the phone, the tunnel's address shows a key screen: type the
key there (capitals and dashes don't matter). **Disconnect** in the app's footer logs that phone out
again. It leaves approvals as they are, so logging back in carries on where you were.

### The first visit on a new address

Each new address needs the token once, because the sign-in belongs to the address. Open
`<address>/?token=<your token>` on the phone; after that the plain address works for 30 days. This
opens it in a private Chrome window on the Mac without showing the token, so you can make a QR code
from it as in step 5:

```bash
open -na "Google Chrome" --args --incognito "https://<address>/?token=$(cat ~/kiro-phone/token)"
```

### Option 1: Cloudflare quick tunnel (free, no account)

Download `cloudflared` for macOS from
[Cloudflare's releases](https://github.com/cloudflare/cloudflared/releases) into `~/kiro-phone`
(git ignores it), then run:

```bash
~/kiro-phone/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8787
```

It prints an address like `https://random-words.trycloudflare.com`; give it a minute before it
opens. The address stays the same while cloudflared keeps running, and changes every time it starts
again, so each restart means a new first visit. Cloudflare says quick tunnels are for testing only.

### Option 2: Cloudflare named tunnel (a fixed address on your own domain)

You need a free Cloudflare account and a domain on it.

1. In the Cloudflare dashboard, go to Networking → Tunnels → Create a tunnel, choose Cloudflared and
   name it `kiro-phone`. Copy only the token from the install command it shows. You don't need the
   service that command installs: running cloudflared as yourself is enough.
2. Add a route to the tunnel: a public hostname such as `kiro.yourdomain.com`, type HTTP, URL
   `localhost:8787`.
3. Save the token without pasting it anywhere: copy it, then run
   `pbpaste > ~/kiro-phone/cloudflare-token && chmod 600 ~/kiro-phone/cloudflare-token`. Git
   ignores this file. The token works like a password for the tunnel.
4. Run the tunnel:
   `~/kiro-phone/cloudflared tunnel --no-autoupdate run --token-file ~/kiro-phone/cloudflare-token`
5. On the phone, make the first visit to `https://kiro.yourdomain.com/?token=…`, type the key, and
   add it to the home screen. The address never changes, so the sign-in lasts 30 days.

Optional: Cloudflare Access can put a sign-in page in front of the address that emails you a
one-time code. It's free for up to 50 users, but Cloudflare asks for a card on file.

### Option 3: ngrok

`remote/start.sh` starts the server if it isn't running, opens an ngrok tunnel and prints the phone
link. It needs the `ngrok` program in `~/kiro-phone` or on your PATH, and a free ngrok account (run
`ngrok config add-authtoken <your token>` once). On the free plan ngrok keeps the same address for
you. It allows 20,000 requests a month, which is about 7 hours of watching at the app's refresh rate.

### Start it when you log in

`remote/com.kiro.phone.plist` is a login item that runs `remote/start.sh` (the ngrok route) when you
log in, and starts it again if it stops. It's off until you install it, so only do that once the
tunnel works by hand:

```bash
sed "s|__HOME__|$HOME|g" ~/kiro-phone/remote/com.kiro.phone.plist > ~/Library/LaunchAgents/com.kiro.phone.plist
launchctl load -w ~/Library/LaunchAgents/com.kiro.phone.plist
```

To turn it off: `launchctl unload -w ~/Library/LaunchAgents/com.kiro.phone.plist`, then delete that
file. For a Cloudflare tunnel, `start.sh` would need to run cloudflared instead of ngrok.

Cloudflare and ngrok both decrypt the traffic at their end, so they can see what passes through: chat
text and commands. A VPN between your phone and the Mac, such as Tailscale, avoids that.

## Using it

- **Side menu** (tap ☰ or swipe in from the left edge): every project with Kiro chats. Each shows a
  dot (amber = needs you, blue = working, grey = idle), its chat count, and a tag: **On** or **Off**
  for a workspace that can ask for approvals, with the time it has left, or **View only**. One
  project is on screen at a time.
- **Chat list:** chats grouped into folders (see below), with All / Active / Needs you filters.
- **A chat:** your messages and Kiro's replies, formatted, plus one-line activity labels. Raw command
  output is never shown, and long token-like strings are hidden.
- **Approvals:** when a chat wants to run a shell command, it turns amber ("Needs you"). Open it and
  a sheet rises with the command and **Allow** / **Reject**. Swipe the sheet down to read the chat;
  the command keeps waiting.
- **Footer:** the Approvals switch for the workspace on screen (greyed out as "View only" where it
  can't be used), and **Disconnect**, which logs this phone out (away from home it goes back to the
  key screen). Disconnect leaves approvals as they are.

While a workspace's approvals are on:

- Its shell commands wait for your phone. Everything else in that workspace, such as reading and
  editing files, runs without asking. Two kinds still ask on the laptop: file tools on paths outside
  the workspace, and edits to Kiro's protected `.kiro` folders (agents, hooks, powers, workflows).
- The Mac is kept from going to sleep on its own (macOS's `caffeinate`). Closing the lid still puts
  it to sleep, and then nothing runs and the phone can't reach it.
- A workspace other than the main one switches to allow-everything only when its first command
  reaches your phone. That proves Kiro runs the hook there, since Kiro runs no hooks in a window it
  doesn't trust.

Switching a workspace off or stopping the server puts the real rules back at once. After a crash or
a Mac restart, the server puts them back the next time it starts, and it always starts with every
workspace off. Enables keep counting across restarts.

### Moving chats between folders

This works with the Session Folders extension for Kiro, which files chats into folders. Without it,
every chat sits under "No folder".

Press and hold a chat in the list (right-click on a computer). A "Move to folder" sheet lists that
project's folders and "No folder", with a tick on the current one. Tap one and the chat moves; a
note offers **Undo** for a few seconds. Kiro's folder views update within about a second.

- Only the chat's own project's folders are offered.
- The phone only moves chats. Making, renaming and deleting folders stays in Kiro.
- It changes that one chat's entry in the extension's `layout.json`, writing the whole file at once
  the way the extension does, and won't write a file it can't read.

## Stop, restart, remove

```bash
kill $(lsof -tiTCP:8787 -sTCP:LISTEN)   # stop: switches every workspace off and puts the rules back first
```

- **Restart:** stop it, then start it again (step 3). Only one server can use port 8787.
- **After a Mac restart:** start it again, unless you've installed the login item.
- **Remove:** turn off the login item if you installed it, stop the server and any tunnel, then
  delete `~/.kiro/hooks/kiro-phone-gate.json` and `~/kiro-phone`. If the server ever stopped hard
  while approvals were on, start it once and stop it again first: starting puts back any rules it
  left on allow-everything.

## Tests

```bash
python3 ~/kiro-phone/tests/run_all.py
```

Each test starts its own throwaway server on its own port (8795 to 8800) with temp copies of the
rules files and keys, so none of them touches your real rules, your keys or the server on 8787. A
few read your real chat records: they use the main workspace from `local.json`, or else the
workspace with the most chats, and skip when the Mac has no Kiro chats.

## Files

In the repo:

- `server.py`: the server (chat viewer, approvals engine, access key, the phone's API and the
  Mac-only API).
- `gate.py`: run by Kiro's hook before each tool call while any workspace's approvals are on.
- `approvals`: the Mac script from steps 5 and 7 and the access key.
- `web/`: the phone app, and `locked.html`, the key screen.
- `remote/`: `start.sh` (server and ngrok tunnel) and `com.kiro.phone.plist` (the login item).
- `tests/`: the tests and `run_all.py`.
- `docs/TIMELINE.md`: what was decided and built, in order.

Made on the Mac and never committed (see `.gitignore`):

- `token`, `mac-key`: the phone's sign-in token and the Mac script's key. Secret.
- `access-key`: the current access key's fingerprint and end time (not the key itself).
- `cloudflare-token`, `ngrok.yml`: a tunnel's credentials, if you set one up. Secret.
- `server.log`: the server's output, including the phone link with the token.
- `enabled.json`: the workspaces enabled from the Mac, with their end times.
- `approvals.on`: exists only while some workspace's approvals are on.
- `local.json`: your settings (step 2).
- `cloudflared`, `ngrok`, `remote/*.log`: tunnel programs and their logs.

## Privacy and safety

- Reading chats is read-only, and the phone never writes to a chat. Outside its own folder, the
  server writes only Kiro's hook file, a workspace's Kiro rules while its approvals are on (backed
  up and put back), and a chat's folder entry in `layout.json` when you move it.
- The server listens on every network the Mac is connected to, and the token is what keeps other
  devices out. Only use it on networks you trust.
- Through a tunnel, the token and the access key both have to be right. The key lasts 48 hours, and
  making a new one logs out every phone using the old one.
- Only the `approvals` script, with `mac-key`, can enable a workspace or make a key, and its
  requests are refused if they come through a tunnel. The phone can only switch an enabled
  workspace on or off.
- The Kiro agent never edits the rules files itself. Only the server does, when you use the switch.

## Known limits

- A Kiro window opened before its folder was trusted runs no hooks until it's reloaded.
- Rules you add on the laptop while a workspace's approvals are on (for example "always accept") are
  lost when they go off, because the backup from before is put back.
- If the server stops hard while approvals are on, every shell command in trusted windows asks on the
  laptop until the server starts again.
- A shell command from a chat whose workspace is off, run in a folder of a workspace that's on, also
  goes to the phone.
- Lid closed means the Mac is asleep: nothing runs and the phone can't reach it.
- The access key runs out after 48 hours, so make a fresh one if you'll be away longer.
