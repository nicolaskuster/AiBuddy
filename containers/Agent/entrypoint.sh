#!/bin/bash
set -euo pipefail

# Runs as root so it can update the system trust store, then drops to the
# non-root buddy user for the actual session (see docker-compose.yml and the
# Dockerfile for how the CA cert gets here).
CA_SRC=/run/ai-buddy-ca/ai-buddy-ca.crt
CA_DST=/usr/local/share/ca-certificates/ai-buddy-ca.crt

# The proxy may still be generating its CA when this container starts
# (depends_on only orders startup, it doesn't wait for readiness).
for _ in $(seq 1 30); do
  [ -f "$CA_SRC" ] && break
  sleep 0.5
done

if [ -f "$CA_SRC" ]; then
  if ! cmp -s "$CA_SRC" "$CA_DST" 2>/dev/null; then
    cp "$CA_SRC" "$CA_DST"
    update-ca-certificates
  fi
else
  echo "warning: ai-buddy proxy CA not found at $CA_SRC — HTTPS egress via the proxy will fail until it appears and the container is restarted" >&2
fi

exec runuser -u "${USER_NAME:-buddy}" -- "$@"
