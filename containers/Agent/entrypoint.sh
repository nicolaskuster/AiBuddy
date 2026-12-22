#!/bin/bash
set -euo pipefail

# A fresh state volume is empty; the symlinks in $HOME point into it.
mkdir -p /state/claude /state/opencode/{config,share,state} /state/pi /state/gh /state/gcloud /state/azure

# The suffix must match the source key in the project's NuGet.config.
if token="$(gh auth token 2>/dev/null)"; then
  export NuGetPackageSourceCredentials_galaxus_github="Username=ai-buddy;Password=$token"
fi
unset token

# Re-register the MCP servers whenever mcp-setup.sh changed (i.e. after a
# build with a new server list). Their config lives in /state, so this can't
# happen at build time.
mcp_hash="$(sha256sum /usr/local/bin/mcp-setup.sh | cut -d' ' -f1)"
if [ "$(cat /state/.mcp-setup.sha256 2>/dev/null)" != "$mcp_hash" ]; then
  echo "⚙ Registering MCP servers..."
  if /usr/local/bin/mcp-setup.sh >/state/mcp-setup.log 2>&1; then
    echo "$mcp_hash" > /state/.mcp-setup.sha256
  else
    echo "⚠ MCP setup failed, see /state/mcp-setup.log" >&2
  fi
fi

dg-mcp-restart

exec "$@"
