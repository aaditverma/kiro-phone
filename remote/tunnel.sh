#!/bin/sh
# Kiro Phone: a Cloudflare quick tunnel, so the phone can reach this Mac from any
# network. Free, no account. Its https address (something.trycloudflare.com) stays
# the same while this keeps running and changes when it restarts; the server reads
# it from the tunnel's status page (127.0.0.1:20241/quicktunnel) and alerts the
# phone when it changes. Off the home network the phone also needs the token and
# the 48-hour key.
#
# Run by the login item remote/com.kiro.phone.tunnel.plist, which restarts it if it
# stops. Needs the cloudflared program in the Kiro Phone folder (README: Away from home).
APP="$(cd "$(dirname "$0")/.." && pwd)"
# The port: KIRO_PHONE_PORT, else "port" in local.json, else 8787.
PORT="${KIRO_PHONE_PORT:-$(python3 -c 'import json,sys
try: p = json.load(open(sys.argv[1])).get("port")
except Exception: p = None
print(p if isinstance(p, int) and not isinstance(p, bool) and 1024 <= p <= 65535 else 8787)' "$APP/local.json" 2>/dev/null || echo 8787)}"
if [ ! -x "$APP/cloudflared" ]; then
  echo "cloudflared isn't in $APP (README: Away from home)." >&2
  sleep 300   # don't let the login item retry every few seconds
  exit 1
fi
exec "$APP/cloudflared" tunnel --no-autoupdate --metrics 127.0.0.1:20241 --url "http://127.0.0.1:$PORT"
