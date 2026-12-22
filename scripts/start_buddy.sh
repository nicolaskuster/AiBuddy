#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
WORKSPACE="$PWD"
COMPOSE=(docker compose -f "$REPO_ROOT/docker-compose.yml")

ARGS=(-v "$WORKSPACE:/workspace")

# Git identity and settings from the host, read-only.
for gitconfig in "$HOME/.gitconfig" "${XDG_CONFIG_HOME:-$HOME/.config}/git/config"; do
  if [ -f "$gitconfig" ]; then
    ARGS+=(-v "$gitconfig:/home/buddy/.gitconfig:ro")
    break
  fi
done

# Host clipboard via the Wayland socket (copy and image paste in the TUIs).
if [ -z "${AI_BUDDY_NO_CLIPBOARD:-}" ] && [ -n "${WAYLAND_DISPLAY:-}" ]; then
  wayland_socket="$WAYLAND_DISPLAY"
  [[ "$wayland_socket" == /* ]] || wayland_socket="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/$wayland_socket"
  if [ -S "$wayland_socket" ]; then
    ARGS+=(-v "$wayland_socket:/run/buddy-runtime/wayland-0"
           -e WAYLAND_DISPLAY=wayland-0)
  fi
fi

# `run --rm` removes only the agent; stop the Docker engine as well.
trap '"${COMPOSE[@]}" down >/dev/null 2>&1' EXIT

echo "▶ Starting container..."
"${COMPOSE[@]}" run --rm "${ARGS[@]}" agent
