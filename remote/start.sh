#!/bin/sh
# Kiro Phone — reach the phone from off your home network.
#
# One-time setup (do this once, then forget it):
#   1. Free ngrok account:  https://dashboard.ngrok.com/signup
#   2. Copy your authtoken: https://dashboard.ngrok.com/get-started/your-authtoken
#   3. Tell ngrok about it:  ~/kiro-phone/ngrok config add-authtoken <YOUR_TOKEN>
#
# After that, run this whenever you want the phone reachable while away. It
# starts the Kiro Phone server (if it isn't already up) and opens the ngrok
# tunnel. On the free plan ngrok reuses your stable dev domain
# (something.ngrok-free.app) each time — that domain is the phone's address.
set -eu

APP="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${KIRO_PHONE_PORT:-$(python3 -c 'import json,sys
try: p = json.load(open(sys.argv[1])).get("port")
except Exception: p = None
print(p if isinstance(p, int) and not isinstance(p, bool) and 1024 <= p <= 65535 else 8787)' "$APP/local.json" 2>/dev/null || echo 8787)}"

if [ -x "$APP/ngrok" ]; then NGROK="$APP/ngrok"; else NGROK="$(command -v ngrok || true)"; fi
if [ -z "${NGROK:-}" ]; then
  echo "ngrok isn't installed. Put the ngrok program in $APP or on your PATH, or use a" >&2
  echo "Cloudflare tunnel instead (README: Reach it away from home). On a work computer," >&2
  echo "check your company's rules first: some security software deletes tunnel programs." >&2
  exit 1
fi

# Start the server only if nothing is already listening on the port.
if ! lsof -tiTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Starting the Kiro Phone server on port $PORT ..."
  ( cd "$APP" && nohup python3 -u server.py > server.log 2>&1 & )
  sleep 1
fi

# Open the tunnel in the background, then read the public URL from ngrok's own
# local inspection API so we can print the exact link to open on the phone.
"$NGROK" http "$PORT" --log stdout > "$APP/remote/ngrok.log" 2>&1 &
NGPID=$!
trap 'kill "$NGPID" 2>/dev/null || true' INT TERM

URL=""
i=0
while [ "$i" -lt 40 ]; do
  URL=$(curl -s http://127.0.0.1:4040/api/tunnels 2>/dev/null | python3 -c '
import sys, json
try:
    d = json.load(sys.stdin)
    u = [t["public_url"] for t in d.get("tunnels", []) if str(t.get("public_url","")).startswith("https")]
    print(u[0] if u else "")
except Exception:
    print("")' 2>/dev/null)
  [ -n "$URL" ] && break
  i=$((i + 1))
  sleep 0.5
done

TOKEN=$(cat "$APP/token" 2>/dev/null || true)
echo
if [ -n "$URL" ]; then
  echo "Kiro Phone is online at:  $URL"
  echo
  echo "On the phone the FIRST time, open this (it signs you in, then remembers):"
  echo "    $URL/?token=$TOKEN"
  echo "After that, $URL/ is enough. Then type your 48-hour access key."
  echo "Make a key on the Mac with:  $APP/approvals key"
else
  echo "Tunnel didn't report a URL. Check $APP/remote/ngrok.log"
  echo "(The usual cause is a missing authtoken: run"
  echo " $APP/ngrok config add-authtoken <YOUR_TOKEN> once, then rerun this.)"
fi
echo
echo "Leave this running. Ctrl+C stops the tunnel; the server keeps running."
wait "$NGPID"
