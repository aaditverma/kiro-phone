# Kiro Phone

Watch your Mac's Kiro chats on your phone, and allow or reject the shell commands they want to
run. For macOS and the Kiro IDE. Python 3 only, nothing to install.

## Set up

**1. Get the code.** It must be in `~/kiro-phone`.

```bash
gh repo clone aaditverma/kiro-phone ~/kiro-phone
```

**2. Optional: pick a main workspace.** It's always enabled for approvals and opens first on the
phone.

```bash
echo '{"main_workspace": "~/path/to/project"}' > ~/kiro-phone/local.json
```

**3. Start the server.**

```bash
cd ~/kiro-phone && nohup python3 -u server.py >> server.log 2>&1 &
curl -s http://127.0.0.1:8787/healthz    # prints ok
```

**4. Trust your workspaces in Kiro.** Cmd+Shift+P → "Workspaces: Manage Workspace Trust". In a window
that was already open, then run Cmd+Shift+P → "Developer: Reload Window".

**5. Open it on your phone.** The phone and the Mac must be on the same network: your home Wi-Fi,
or the Mac joined to your phone's hotspot. This opens the sign-in link in a private Chrome window.
Right-click the page → "Create QR code for this page", and scan the code with your phone.

```bash
open -na "Google Chrome" --args --incognito "$(~/kiro-phone/approvals link | head -1)"
```

The Mac gets a different address on each network, so run it again after you switch. A hotspot's
address can change each time you turn the hotspot on. No access key is needed on either network.

**6. Add it to the home screen.**
- Android: Native Alpha (Play Store), with full screen on.
- iPhone: Safari → Share → Add to Home Screen.

**7. Let other workspaces ask for approvals** (7 days unless you say otherwise, at most 30).

```bash
~/kiro-phone/approvals enable <name> [--days N]
~/kiro-phone/approvals disable <name>
~/kiro-phone/approvals status
```

## Away from home

This is for when the phone and the Mac are on different networks, for example the Mac at home and
you on mobile data.

**1. Make an access key before you leave.** It lasts 48 hours. Type it on the phone's key screen.

```bash
~/kiro-phone/approvals key
```

**2. Run a tunnel.** First put
[`cloudflared`](https://github.com/cloudflare/cloudflared/releases) in `~/kiro-phone`.

- **Quick tunnel:** free, with no account. It gets a new address each time it starts.

  ```bash
  ~/kiro-phone/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8787
  ```

- **Named tunnel:** a fixed address on your own domain.
  1. In the Cloudflare dashboard, go to Networking → Tunnels → Create a tunnel → Cloudflared, and
     copy just its token.
  2. Add a route: `kiro.yourdomain.com` → HTTP `localhost:8787`.
  3. Copy the token, then save it and run the tunnel:

     ```bash
     pbpaste > ~/kiro-phone/cloudflare-token && chmod 600 ~/kiro-phone/cloudflare-token
     TUNNEL_TOKEN="$(cat ~/kiro-phone/cloudflare-token)" ~/kiro-phone/cloudflared tunnel --no-autoupdate run
     ```

- **ngrok:** run `~/kiro-phone/remote/start.sh`. It needs the `ngrok` program, and
  `ngrok config add-authtoken <token>` once.

**3. Sign the phone in on the tunnel address.** You only need this once per address. Make a QR code
from the private window as in step 5 of Set up.

```bash
open -na "Google Chrome" --args --incognito "https://<address>/?token=$(cat ~/kiro-phone/token)"
```

**Start at login.** This runs `remote/start.sh`, the ngrok route.

```bash
sed "s|__HOME__|$HOME|g" ~/kiro-phone/remote/com.kiro.phone.plist > ~/Library/LaunchAgents/com.kiro.phone.plist
launchctl load -w ~/Library/LaunchAgents/com.kiro.phone.plist
```

Never open port 8787 to the internet itself. Keep `token`, `mac-key`, `server.log` and
`cloudflare-token` private. Git ignores them.

## Stop, remove, test

```bash
kill $(lsof -tiTCP:8787 -sTCP:LISTEN)                              # stop; puts the Kiro rules back
launchctl unload -w ~/Library/LaunchAgents/com.kiro.phone.plist    # stop starting at login
rm ~/.kiro/hooks/kiro-phone-gate.json                              # remove, after stopping
python3 ~/kiro-phone/tests/run_all.py                              # tests; the .js ones need Node.js
```
