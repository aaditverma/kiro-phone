# Kiro Phone

Watch your Mac's Kiro chats on your phone, and allow or reject the shell commands they want to
run. For macOS and the Kiro IDE only. The app is Python 3 only (3.9 or later). Last tested with
Kiro 1.6.42: it reads Kiro's own files, so a newer Kiro may change how it behaves, and the phone
says so when the versions differ.

Kiro can run the Terminal steps for you: after step 1, open the folder in Kiro and ask it to set
up Kiro Phone from this README. Steps marked **(you)** are clicks in Kiro, taps on your phone, or
commands that print a secret, so do those yourself.

Any folder works. These steps use `~/kiro-phone`: if you cloned it somewhere else, use that folder
instead.

## Set up

**1. Get the code.**

```bash
git clone https://github.com/aaditverma/kiro-phone.git ~/kiro-phone
```

**2. Run setup.** It checks the Mac (Python, Kiro, Session Folders, Chrome), then installs the
login item that starts the server now and at every login, and restarts it if it stops. Running it
again changes nothing that's already set up.

```bash
cd ~/kiro-phone && ./setup --check    # what it found; changes nothing
./setup                               # install and start the server
```

Optional settings, saved in `local.json` (git leaves it out). Give them to `./setup`, or to it
again later:
- `--main-workspace ~/path/to/project`: a workspace that's always enabled for approvals and opens
  first on the phone.
- `--alerts default`: phone alert taps open the phone's default browser instead of Chrome.
- `--port N`: another port than 8787.

**Folders, optional:** `./setup --folders` adds the Session Folders add-on (in `session-folders/`)
to Kiro, for every window. You get a Session Folders tab for sorting chats into folders, and the
phone shows the same folders and can move chats between them. Without it, the phone lists chats
without folders. Afterwards, reload each Kiro window, and quit and reopen Kiro (Cmd+Q) for Agent
Focus. Running it again does nothing while that version is installed.

To restart the server, run `kill $(lsof -tiTCP:8787 -sTCP:LISTEN)`: it comes back by itself, with
every workspace's approvals off. A second server started by hand stops at once and changes
nothing.

**3. (you) Trust your workspaces in Kiro.** Cmd+Shift+P → "Workspaces: Manage Workspace Trust". In
a window that was already open, then run Cmd+Shift+P → "Developer: Reload Window".

**4. (you) Open it on your phone.** The phone and the Mac must be on the same network: your home
Wi-Fi, or the Mac joined to your phone's hotspot. This opens the sign-in link in a private Chrome
window. Right-click the page → "Create QR code for this page", and scan the code with your phone.

```bash
open -na "Google Chrome" --args --incognito "$(~/kiro-phone/approvals link | head -1)"
```

Save the whole link from your phone's address bar in your password manager: away from home, the
sign-in page asks for it. The Mac gets a different address on each network, so run the command
again after you switch. A hotspot's address can change each time you turn the hotspot on. No
access key is needed on either network.

**5. (you) Add it to the home screen.**
- Android: Native Alpha (Play Store), with full screen on.
- iPhone: Safari → Share → Add to Home Screen.

**6. Let other workspaces ask for approvals** (7 days unless you say otherwise, at most 30).

```bash
~/kiro-phone/approvals enable <name> [--days N]
~/kiro-phone/approvals disable <name>
~/kiro-phone/approvals status
```

**7. (you) Phone alerts.** Your phone buzzes the moment a command waits for you, and when a chat
finishes, asks you something, stops on an error, waits on a laptop prompt or goes quiet for 20
minutes. Alerts only come from workspaces whose approvals are on. Tapping one opens that chat.
They go through [ntfy](https://ntfy.sh), a free push service, and carry the workspace and chat
names but never a command, a reply, your token or your key. Run this yourself: it prints your
private channel name.

```bash
~/kiro-phone/approvals notify        # prints your private channel name and sends a test alert
~/kiro-phone/approvals notify off    # stop alerts (the channel is kept)
```

On the phone, install ntfy (Play Store or App Store), tap +, type the channel name, turn on
Instant delivery, and subscribe. Then run `approvals notify` again for a test alert. On Android,
set ntfy's battery use to Unrestricted so alerts aren't delayed.

Alert taps open Chrome, which needs your sign-in once per address. To use the phone's default
browser instead, for example on an iPhone, save that and restart the server:

```bash
cd ~/kiro-phone && ./setup --alerts default && kill $(lsof -tiTCP:8787 -sTCP:LISTEN)
```

**8. Optional: send prompts from the phone.** A message box under an open chat sends your text
into that chat on the Mac, as if you had typed it there. It works only in a workspace a Kiro window
has open (that window opens the chat first if it isn't open), only while the chat isn't working,
and only where the workspace's approvals are on, so its commands still come to your phone. 100 a
day. With Prompting on, the phone can also stop a working chat, and take a chat back to one of
your messages: press and hold the message, then Restore. First install the small Kiro extension that hands the
message to Kiro:

```bash
cd ~/kiro-phone && kiro --install-extension "$(python3 extension/build.py)"
```

**(you)** Then reload each Kiro window when no chat in it is working: Cmd+Shift+P →
"Developer: Reload Window". Enable a workspace for prompting (7 days unless you say otherwise, at
most 30; every workspace needs this, the main one too), then switch Prompting on from the phone:
tap the On / Off button at the top right, then the Prompting switch:

```bash
~/kiro-phone/prompting enable <name> [--days N]
~/kiro-phone/prompting disable <name>
~/kiro-phone/prompting status
```

## Away from home

For when the phone and the Mac are on different networks, for example the Mac at home and you on
mobile data. This uses a free Cloudflare quick tunnel: no account and no domain.

**1. Get `cloudflared`** into `~/kiro-phone`. On a work computer, check first that tunnel programs
are allowed: some security software deletes them. This gets version 2026.12.0, the one Kiro Phone
was tested with, and before running it checks with macOS that it's signed by Cloudflare (Apple's
code signing, Cloudflare's team ID 68WVV388M8). If it isn't, it's deleted and nothing runs.

```bash
cd ~/kiro-phone && curl -fsSL -o cloudflared.tgz \
  "https://github.com/cloudflare/cloudflared/releases/download/2026.12.0/cloudflared-darwin-$(uname -m | sed s/x86_64/amd64/).tgz" \
  && tar -xzf cloudflared.tgz && rm cloudflared.tgz \
  && { codesign --verify --strict cloudflared && codesign -dv cloudflared 2>&1 | grep -q '^TeamIdentifier=68WVV388M8$' \
       || { echo "cloudflared isn't signed by Cloudflare, so it was deleted"; rm -f cloudflared; false; }; } \
  && ./cloudflared --version
```

For a newer version, change `2026.12.0` in the link to one from Cloudflare's
[releases page](https://github.com/cloudflare/cloudflared/releases).

**2. Start the tunnel, now and at every login.** A login item runs it and restarts it if it stops.

```bash
cd ~/kiro-phone && sed "s|__APP__|$PWD|g" remote/com.kiro.phone.tunnel.plist > ~/Library/LaunchAgents/com.kiro.phone.tunnel.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.kiro.phone.tunnel.plist
sleep 30; ~/kiro-phone/approvals status    # "away address" shows https://something.trycloudflare.com
```

The address stays the same while the tunnel runs, and changes when it restarts: after a Mac
restart, a crash, or Cloudflare dropping it. With phone alerts on, a "Kiro Phone · new address"
alert brings you each new one, and while the tunnel is up, alert taps open it. The Mac must stay
awake with its lid open. While Kiro Phone runs, it won't fall asleep on its own, and when
Cloudflare drops the tunnel, a new one starts by itself.

To keep it running with the lid closed (in a bag), an admin can switch the Mac's sleep off with
`sudo pmset -a disablesleep 1`, and back on with `sudo pmset -a disablesleep 0`. While it's off, the
Mac never sleeps, so it gets warm and uses its battery faster; switch it on only while you're away.
Kiro Phone then also starts a new tunnel with the lid closed. `pmset -g | grep -i sleepdisabled`
shows `SleepDisabled 1` while it's off.

**3. (you) Make an access key before you leave.** It lasts a week, and only the Mac can make a
new one. Run it yourself: it prints the key. Keep it in your password manager.

```bash
~/kiro-phone/approvals key
```

**Optional: (you) an authenticator app, for when you have no key.** Set it up once, at the Mac, in
Terminal yourself (it shows a setup key). In any authenticator app (Google Authenticator,
Microsoft Authenticator and the like), add an account with "Enter a setup key", then type the
code the app shows.

```bash
~/kiro-phone/approvals authenticator        # approvals authenticator off removes it
```

Away from home with no key, type the app's 6-digit code where the key screen asks for the key. It
signs you in and shows a new key once. Each code works once, 5 wrong codes in a row pause codes for
15 minutes, and each code sign-in sends a phone alert.

**4. (you) Sign in at the tunnel address,** once per address: tap the new-address alert, or open
the away address in Chrome. Paste your sign-in link from step 4 of Set up, then type the key (or an
authenticator code). The key screen adds the hyphens as you type.

**Other routes**, if the quick tunnel doesn't suit you:
- **Named tunnel:** a fixed address on your own domain. In the Cloudflare dashboard, go to
  Networking → Tunnels → Create a tunnel → Cloudflared, copy just its token, and add a route:
  `kiro.yourdomain.com` → HTTP `localhost:8787`. Then save the token and run the tunnel instead of
  step 2's login item:

  ```bash
  pbpaste > ~/kiro-phone/cloudflare-token && chmod 600 ~/kiro-phone/cloudflare-token
  TUNNEL_TOKEN="$(cat ~/kiro-phone/cloudflare-token)" ~/kiro-phone/cloudflared tunnel --no-autoupdate run
  ```

- **ngrok:** run `~/kiro-phone/remote/start.sh`. It needs the `ngrok` program, and
  `ngrok config add-authtoken <token>` once.

Never open port 8787 to the internet itself. Keep `token`, `mac-key`, `ext-key`, `notify.json`,
`server.log` and `cloudflare-token` private. Git ignores them.

## Stop, remove, test

```bash
# stop the server and the tunnel, and remove their login items (the server puts the Kiro rules back)
for n in server tunnel; do launchctl bootout gui/$(id -u)/com.kiro.phone.$n; rm -f ~/Library/LaunchAgents/com.kiro.phone.$n.plist; done
rm ~/.kiro/hooks/kiro-phone-gate.json    # remove the hook, after stopping
kiro --uninstall-extension local.kiro-phone-bridge    # remove the prompting extension, then reload Kiro's windows
kiro --uninstall-extension local.kiro-session-folders    # remove the folders add-on, then reload Kiro's windows
python3 ~/kiro-phone/tests/run_all.py    # tests; the .js ones need Node.js
```
