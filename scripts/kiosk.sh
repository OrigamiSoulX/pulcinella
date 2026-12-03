#!/usr/bin/env bash
# Apre Pulcinella a schermo intero, microfono e audio consentiti senza clic.
URL="${URL:-http://127.0.0.1:8765/?kiosk=1}"
until curl -sf http://127.0.0.1:8765/api/health >/dev/null; do sleep 2; done
BROWSER=$(command -v chromium || command -v chromium-browser || command -v google-chrome)
exec "$BROWSER" --kiosk --noerrdialogs --disable-infobars --disable-session-crashed-bubble \
  --use-fake-ui-for-media-stream --autoplay-policy=no-user-gesture-required \
  --check-for-update-interval=31536000 --user-data-dir="$HOME/.pulcinella-kiosk" "$URL"
