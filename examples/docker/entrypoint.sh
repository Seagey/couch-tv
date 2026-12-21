#!/bin/sh
# Start the bridge. Before that:
#  - no config.json yet: say so and stop, rather than crash-looping
#  - no phone remote yet (remote/dist): build it once, so a Linux server needs no other computer
#  - for an LG: give LG's ares tools the TV's Developer Mode key
# A Samsung, Google TV or Android TV needs none of the LG part; leave TV_IP unset.
# Based on a setup by ChrisFWCB (issue #56).
set -e
if [ ! -f /app/config.json ]; then
  echo "couch-tv: /app/config.json is missing. Copy config.example.json to config.json in the repo"
  echo "folder and edit it (docs/DOCKER.md, step 1), then restart this container."
  sleep 30
  exit 1
fi
if [ ! -f /app/remote/dist/index.html ] && [ -f /app/remote/package.json ]; then
  echo "couch-tv: building the phone remote (first start only, a minute or two)"
  ( cd /app/remote && npm ci --no-audit --no-fund && npm run build ) \
    || echo "couch-tv: the phone remote did not build; the bridge still starts (see docs/DOCKER.md)"
fi
ARES_DEVICE="${ARES_DEVICE:-lounge}"
KEY="/app/lg-key/${ARES_DEVICE}_webos"
if [ -n "$TV_IP" ]; then
  mkdir -p /root/.ssh
  if [ -f "$KEY" ]; then
    cp "$KEY" "/root/.ssh/${ARES_DEVICE}_webos"
    chmod 600 "/root/.ssh/${ARES_DEVICE}_webos"
  else
    echo "no Developer Mode key at $KEY (see docs/LG.md, step 2)"
  fi
  if ! ares-setup-device -l 2>/dev/null | grep -q "^${ARES_DEVICE} "; then
    ares-setup-device -a "$ARES_DEVICE" -i "username=prisoner" -i "host=${TV_IP}" -i "port=9922" \
      -i "privatekey=${ARES_DEVICE}_webos" -i "passphrase=${LG_PASSPHRASE}" >/dev/null \
      || echo "ares-setup-device failed"
  fi
fi
exec /venv/bin/python /app/bridge/server.py
