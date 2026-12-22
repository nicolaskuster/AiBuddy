#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# The DG MCP server repo and its NuGet feed are private.
GH_TOKEN="${GH_TOKEN:-$(gh auth token 2>/dev/null || true)}"
if [ -z "$GH_TOKEN" ]; then
  echo "✖ No GitHub token: run 'gh auth login -s read:packages' on the host or set GH_TOKEN." >&2
  exit 1
fi
export GH_TOKEN

echo "⚙ Building AI Buddy..."
HOST_UID="$(id -u)" HOST_GID="$(id -g)" \
docker compose -f "$REPO_ROOT/docker-compose.yml" build --pull
