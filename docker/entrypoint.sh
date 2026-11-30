#!/bin/sh
# First start: give the container a config (app-owned data under /data,
# listening on all container interfaces; compose maps the port to localhost).
set -e
if [ ! -f /config/config.toml ]; then
  cp /app/docker/config.docker.toml /config/config.toml
  echo "wrote /config/config.toml from the Docker defaults; edit it or use the Settings pages"
fi
cd /app/backend
exec uv run --frozen --no-sync literaturescout
