# AI Buddy

`AI Buddy` is a Docker-based dev container setup that gives you a ready-to-use shell with AI CLIs installed.

Included tools:
- `claude`
- `opencode`
- `pi`
- `gh` (GitHub CLI)
- `gcloud` (Google Cloud CLI)
- `az` (Azure CLI)
- `.NET SDK`
- Docker CLI with `compose` and `buildx`, connected to an isolated rootless Docker engine
- DG MCP server

The main entry point is the `ai-buddy` script.

## Requirements

- Docker must be installed and running.
- The build needs a GitHub token with the scopes `repo` and `read:packages`: be logged in with `gh` on the host or set `GH_TOKEN`.
- You need to build the image once before starting the container.

## Usage

Build the image:

```bash
./ai-buddy build
```

Start the container in your current directory:

```bash
./ai-buddy start
```

Important:
- `build` builds the agent image with your host UID/GID and pulls fresh base images. Docker Compose pulls the latest stable rootless Docker engine image when needed. Rebuild whenever you want newer CLI versions — the CLIs do not update themselves.
- `start` always mounts your current directory into the container as `/workspace`.
- That means you can run `ai-buddy start` from any project directory.
- The setup supports one active AI Buddy session at a time. Concurrent starts are not blocked and would share the same Docker engine.

## Add It To Your PATH

If you want to use `ai-buddy` globally, symlink it into a directory that is already in your `PATH`.

Example using `~/.local/bin`:

```bash
ln -s ~/code/ai-buddy/ai-buddy ~/.local/bin/ai-buddy
```

If `~/.local/bin` is not in your `PATH` yet, add it in your shell configuration.

After that, you can use it from anywhere:

```bash
ai-buddy build
ai-buddy start
```

Typical workflow inside a project directory:

```bash
cd ~/code/my-project
ai-buddy start
```

Your project directory will then be available inside the container at `/workspace`.

The image is built with your numeric UID/GID, so the agent process owns files it creates in the bind-mounted workspace and the state volume is created with the same owner. The agent starts directly as that unprivileged user and never needs root or additional capabilities. If your UID changes, run `ai-buddy build` again.

## Persistent State

Only login and session state survives a restart; everything else in `/home/buddy` comes fresh from the image. The state lives in the `buddy-state` volume, mounted at `/state`:

| State | Path in `/state` | Reached via |
|---|---|---|
| Claude Code (login, settings, sessions, MCP config and OAuth tokens) | `claude/` | `CLAUDE_CONFIG_DIR`, symlink `~/.claude` |
| OpenCode config (incl. MCP servers) | `opencode/config/` | `OPENCODE_CONFIG_DIR` |
| OpenCode auth, MCP auth, sessions | `opencode/share/`, `opencode/state/` | symlinks `~/.local/share/opencode`, `~/.local/state/opencode` |
| Pi (auth, sessions, MCP config and auth) | `pi/` | `PI_CODING_AGENT_DIR` |
| GitHub CLI login | `gh/` | symlink `~/.config/gh` |
| Google Cloud login | `gcloud/` | symlink `~/.config/gcloud` |
| Azure CLI login | `azure/` | symlink `~/.azure` |

Auto-updates of Claude Code and OpenCode are disabled, so a CLI can never shadow the image copy with a self-updated version. `ai-buddy build` is the only update path.

Log in once inside the container; it sticks across restarts:

```bash
claude                            # follow the login prompt
opencode auth login               # e.g. GitHub Copilot
pi                                # then /login
gh auth login -s read:packages    # read:packages is needed for the NuGet feed
gcloud auth application-default login --no-launch-browser
az login --use-device-code
```

Tools installed with `npm install -g` or `dotnet tool install -g` land in `$HOME` and are on the `PATH`. They are gone after a restart, as only `/state` is persistent; add tools you want to keep to the Dockerfile.

To reset everything, remove the volume: `docker volume rm ai-buddy_buddy-state`.

### Migrating from the old `agent-home` volume

Earlier versions shared the whole home in `ai-buddy_agent-home`. Either log in again, or copy the state over once (after `ai-buddy build`):

```bash
docker run --rm --entrypoint bash \
  -v ai-buddy_agent-home:/old:ro -v ai-buddy_buddy-state:/state ai-buddy-agent -c '
    mkdir -p /state/claude /state/opencode/{config,share,state} /state/pi /state/gh
    cp -a /old/.claude/. /state/claude/
    cp -a /old/.claude.json /state/claude/.claude.json
    cp -a /old/.config/opencode/. /state/opencode/config/ 2>/dev/null
    cp -a /old/.local/share/opencode/. /state/opencode/share/ 2>/dev/null
    cp -a /old/.local/state/opencode/. /state/opencode/state/ 2>/dev/null
    cp -a /old/.pi/agent/. /state/pi/ 2>/dev/null
    true'
docker volume rm ai-buddy_agent-home
```

## Git & GitHub

Your host git config (`~/.gitconfig`, or `~/.config/git/config` if that is what you use) is mounted read-only, so commits carry your name and email. Host-specific entries do not work inside the container — a credential helper such as `osxkeychain` or `manager`, GPG/SSH signing, or `include` paths pointing at host files. A missing credential helper only prints a warning.

For `github.com`, git uses the GitHub CLI inside the container as its credential helper (configured in `/etc/gitconfig`), so `git clone`/`git push` over HTTPS work as soon as `gh auth login` is done. That login is separate from the one on your host.

## Private NuGet Feed (GitHub Packages)

The feed is declared in your project's own `NuGet.config`. The entrypoint takes the token from the container's `gh` login and exports it for the session as

```
NuGetPackageSourceCredentials_galaxus_github=Username=ai-buddy;Password=<token>
```

The token is never written to a `NuGet.config`. Because the variable is set when the container starts, restart the container once after your first `gh auth login`. The welcome banner warns when it is missing.

Things that are easy to get wrong:

- The suffix after `NuGetPackageSourceCredentials_` must exactly match the `key` of the source in your project's `NuGet.config`. NuGet looks up credentials by source name, so a mismatch means they are silently ignored and restore fails with a 401.
- It must be `Password=`, not `ClearTextPassword=`. In this variable the value is used as-is; `ClearTextPassword=` is only recognised inside a `NuGet.config` file and is silently ignored here — again a 401.
- The `gh` login needs the `read:packages` scope. Without it, restore fails with a 403/401. Add it with `gh auth refresh -s read:packages`.

To point at a different feed, change the source in your project's `NuGet.config` and rename the variable in `containers/Agent/entrypoint.sh` to match.

## MCP Servers

The MCP servers for Claude Code, OpenCode, and Pi are defined in `containers/Agent/mcp-setup.sh` as plain `claude mcp add` / `opencode mcp add` / `pi mcp add` calls. Their configuration lives in the state volume, so the script cannot run at build time; instead the entrypoint runs it on start whenever the script changed since its last run (tracked in `/state/.mcp-setup.sha256`, output in `/state/mcp-setup.log`). To add a server, add one `add_http` line and run `ai-buddy build`. Servers you add by hand are kept.

Sign in once per server and client:

- Claude Code: `/mcp` inside a session, then pick the server
- OpenCode: `opencode mcp auth <name>`
- Pi: `pi mcp login <name>`

OAuth flows end with a redirect to `http://localhost:<port>/callback?...`. That port listens inside the container, so the browser on your host shows an error page. Copy the full URL from the address bar and run `curl '<url>'` inside the container (from a second shell on the host: `docker exec -it $(docker ps -qf name=ai-buddy-agent-run) bash`) to complete the login.

Jira and Confluence run through the single `atlassian` server on Atlassian MCP v2. It is a separate OAuth resource, so v1 logins don't carry over: sign in once again per client.

### DG MCP Server

[Dg.McpServer](https://github.com/DigitecGalaxus/Dg.McpServer/tree/master/dotnet) is built into the image from the latest `master` on every `ai-buddy build`. The entrypoint starts it in the background on `http://localhost:9201/mcp`, and it is registered as `dg-mcp` in all CLIs. The log is in `/tmp/dg-mcp.log`.

The server checks once at startup which tools it can offer, so restart it after logging in:

```bash
gcloud auth application-default login --no-launch-browser   # BigQuery tools
az login --use-device-code                                  # SQL tools
dg-mcp-restart
```

- BigQuery runs as the service account `serving-ai-productivity@dg-dp-bqondemand-prod.iam.gserviceaccount.com`. Your Google account needs the `Service Account Token Creator` role on it.
- The SQL tools use your Entra ID login through the Azure CLI and need network access to the backup SQL server.
- Jira and Confluence tools of this server stay off unless `ATLASSIAN_USERNAME` and `ATLASSIAN_API_TOKEN` are set; use the `atlassian` server instead.

## Clipboard

Copying out of a TUI and pasting images into it need access to the host clipboard. When `WAYLAND_DISPLAY` is set on the host, `ai-buddy start` mounts the Wayland socket into the container, and `wl-copy`/`wl-paste` work in both directions. Set `AI_BUDDY_NO_CLIPBOARD=1` to skip that — with the socket mounted, anything in the container can also read your clipboard, including copied passwords.

Without the socket (X11 session, macOS, or opted out), the TUIs fall back to the OSC 52 escape sequence, which only works if your terminal supports it (kitty, WezTerm, foot, Alacritty, iTerm2 with the option enabled; not GNOME Terminal or other VTE terminals) and, inside tmux, with `set -g set-clipboard on`. To select text with the mouse in a TUI that captures the mouse, hold `Shift` while selecting.

## Docker & Testcontainers

`ai-buddy start` starts the latest stable `docker:dind-rootless` sidecar. The Docker CLI and Testcontainers clients in the agent connect to it through `tcp://docker-engine:2375` on the private Compose network. The API is not published on the host, and the host Docker socket is never mounted.

The engine is rootless internally, but Docker currently requires its outer sidecar container to run with `privileged: true`. This is a materially safer boundary than giving the agent the host Docker socket: agent code controls only the nested engine, which has no host paths, agent credentials, or agent home mounted into it. It is not equivalent to VM isolation against malicious code that can exploit the kernel.

The Docker engine data is persisted in a named volume, so subsequent sessions can reuse pulled images. Because the fixed Compose project supports only one active session, concurrent agents would share and could modify each other's Docker resources.

Testcontainers for .NET reads the preconfigured `DOCKER_HOST` and host override automatically. Ryuk remains enabled and receives the rootless daemon socket path through `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE`, allowing it to clean resources after individual test runs during a long-lived agent session.

### Security Boundaries

The container boundary protects the host and the host network. It does not protect the credentials inside the container. Egress is unrestricted, the CLI, GitHub, Google, Azure, and MCP tokens sit in the shared `buddy-state` volume readable by every session in every project, and the NuGet feed token is in the process environment where anything can read it out of `/proc`. Everything running in the container can therefore reach those tokens and send them anywhere. Closing that gap is what the future egress policy step is for; until then, treat every credential the container can see as exposed to whatever the agents run.

The GitHub login in the container has whatever scopes you granted at `gh auth login`; keep them as narrow as your work allows. With the Wayland socket mounted, the container can also read and write your clipboard.

- **The host Docker socket is deliberately not mounted.** The agent can control only the rootless DinD engine. Since the sidecar is privileged, this improves isolation but is not a hard VM-like security boundary.
- **The Docker API is unencrypted.** It is reachable only within the Compose network and is not exposed as a host port. Any container attached to that network can control the nested engine.
- **Network access is unrestricted.** The agent and nested Docker engine can connect directly to destinations reachable from the Docker host.

Notes:
- Compose starts the Docker dependency automatically and waits for its healthcheck. Containers are stopped when the agent exits; named volumes remain available for the next session.
- Agent CLI credentials are shared globally by all agent sessions through the persistent `buddy-state` volume. Logging into the same CLI from two parallel sessions can overwrite the other session's state.
- `ai-buddy start` stops its Compose services (`docker compose down`, volumes are kept) when the agent exits.

## Quick Reference

```bash
ai-buddy build   # build the image
ai-buddy start   # mount current directory into /workspace
```
