#!/bin/bash
# MCP servers for all agent CLIs. Runs on container start whenever this file
# changed. `opencode mcp add` and `pi mcp add` replace existing entries,
# `claude mcp add` refuses duplicates, so remove first.
set -euo pipefail

add_http() {
  local name="$1" url="$2"
  claude mcp remove --scope user "$name" >/dev/null 2>&1 || true
  claude mcp add --scope user --transport http "$name" "$url"
  opencode mcp add "$name" --global --url "$url"
  pi mcp add "$name" --url "$url"
}

# `opencode mcp` has no remove command, so edit its config directly.
remove() {
  local name="$1" config=/state/opencode/config/opencode.json
  claude mcp remove --scope user "$name" >/dev/null 2>&1 || true
  pi mcp remove "$name" >/dev/null 2>&1 || true
  jq --arg name "$name" 'del(.mcp.servers[$name])' "$config" > "$config.new"
  mv "$config.new" "$config"
}

add_http atlassian https://mcp.atlassian.com/v2/mcp
add_http datadog   https://mcp.datadoghq.eu/v1/mcp
add_http backstage https://backstage.devinite.com/backend/api/mcp-actions/v1
add_http dg-mcp    http://localhost:9201/mcp

# Replaced by the single Atlassian v2 server.
remove atlassian-confluence
remove atlassian-jira
