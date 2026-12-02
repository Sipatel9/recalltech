#!/bin/sh
# RecallTech cloud start-up (runs inside the container on every start).
set -e
cd /app/backend

# 1. Settings from the hosting dashboard -> backend/.env
python cloud_env.py

# 2. Device photos live on the permanent disk, so they survive updates.
DATA_DIR="${RECALLTECH_DATA_DIR:-/var/data}"
mkdir -p "$DATA_DIR/device_images"
if [ ! -L device_images ]; then
  rm -rf device_images
  ln -s "$DATA_DIR/device_images" device_images
fi

# 3. Start RecallTech (app + API on one address). --proxy-headers lets the
#    login rate limits see each visitor's real address behind Render's proxy.
exec uvicorn cloud_main:app --host 0.0.0.0 --port "${PORT:-10000}" \
  --proxy-headers --forwarded-allow-ips="*"
