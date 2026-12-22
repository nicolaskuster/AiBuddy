# syntax=docker/dockerfile:1
FROM debian:bookworm-slim

# System dependencies
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive DEBCONF_NOWARNINGS=yes apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
        jq \
        less \
        libicu72 \
        procps \
        unzip \
        wl-clipboard \
        xclip \
    && rm -rf /var/lib/apt/lists/*

# Development tools
RUN mkdir -p /usr/share/dotnet \
    && curl -fsSL https://builds.dotnet.microsoft.com/dotnet/scripts/v1/dotnet-install.sh -o /tmp/dotnet-install.sh \
    && bash /tmp/dotnet-install.sh --channel 10.0 --install-dir /usr/share/dotnet \
    && bash /tmp/dotnet-install.sh --channel 11.0 --install-dir /usr/share/dotnet \
    && ln -s /usr/share/dotnet/dotnet /usr/bin/dotnet \
    && rm /tmp/dotnet-install.sh \
    && dotnet --version

RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && node --version \
    && npm --version

# Only the client is needed; the daemon runs in the rootless DinD sidecar.
RUN install -m 0755 -d /etc/apt/keyrings \
    && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc \
    && chmod a+r /etc/apt/keyrings/docker.asc \
    && printf '%s\n' \
        'Types: deb' \
        'URIs: https://download.docker.com/linux/debian' \
        'Suites: bookworm' \
        'Components: stable' \
        "Architectures: $(dpkg --print-architecture)" \
        'Signed-By: /etc/apt/keyrings/docker.asc' \
        > /etc/apt/sources.list.d/docker.sources \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        docker-buildx-plugin \
        docker-ce-cli \
        docker-compose-plugin \
    && rm -rf /var/lib/apt/lists/* \
    && docker --version \
    && docker buildx version \
    && docker compose version

# GitHub CLI, also used as git credential helper and as NuGet feed token source.
RUN curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /etc/apt/keyrings/githubcli.gpg \
    && chmod a+r /etc/apt/keyrings/githubcli.gpg \
    && printf '%s\n' \
        'Types: deb' \
        'URIs: https://cli.github.com/packages' \
        'Suites: stable' \
        'Components: main' \
        "Architectures: $(dpkg --print-architecture)" \
        'Signed-By: /etc/apt/keyrings/githubcli.gpg' \
        > /etc/apt/sources.list.d/github-cli.sources \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        gh \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system credential.https://github.com.helper '' \
    && git config --system --add credential.https://github.com.helper '!gh auth git-credential' \
    && gh --version

# Google Cloud CLI, source of the application default credentials for BigQuery.
RUN curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg -o /etc/apt/keyrings/google-cloud.asc \
    && chmod a+r /etc/apt/keyrings/google-cloud.asc \
    && printf '%s\n' \
        'Types: deb' \
        'URIs: https://packages.cloud.google.com/apt' \
        'Suites: cloud-sdk' \
        'Components: main' \
        "Architectures: $(dpkg --print-architecture)" \
        'Signed-By: /etc/apt/keyrings/google-cloud.asc' \
        > /etc/apt/sources.list.d/google-cloud.sources \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        google-cloud-cli \
    && rm -rf /var/lib/apt/lists/* \
    && gcloud --version

# Azure CLI, source of the Entra ID token for the SQL databases.
RUN curl -fsSL https://packages.microsoft.com/keys/microsoft.asc -o /etc/apt/keyrings/microsoft.asc \
    && chmod a+r /etc/apt/keyrings/microsoft.asc \
    && printf '%s\n' \
        'Types: deb' \
        'URIs: https://packages.microsoft.com/repos/azure-cli' \
        'Suites: bookworm' \
        'Components: main' \
        "Architectures: $(dpkg --print-architecture)" \
        'Signed-By: /etc/apt/keyrings/microsoft.asc' \
        > /etc/apt/sources.list.d/azure-cli.sources \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        azure-cli \
    && rm -rf /var/lib/apt/lists/* \
    && az --version

# DG MCP server. ADD checks the remote master on every build, so a rebuild picks
# up new commits. BuildKit authenticates the clone with the GIT_AUTH_TOKEN secret.
ADD https://github.com/DigitecGalaxus/Dg.McpServer.git#master /tmp/dg-mcp
RUN --mount=type=secret,id=GIT_AUTH_TOKEN,env=GH_TOKEN \
    NuGetPackageSourceCredentials_galaxus_github="Username=ai-buddy;Password=$GH_TOKEN" \
        dotnet publish /tmp/dg-mcp/dotnet/Dg.McpServer -c Release -o /opt/dg-mcp \
    && rm -rf ~/.nuget ~/.local/share/NuGet

# Session user. UID/GID match the host user (passed by build_buddy.sh), so
# the bind-mounted workspace and the fresh state volume get the right owner
# without a chown step.
ARG UID=1000
ARG GID=1000
RUN groupadd -g ${GID} buddy \
    && useradd -m -u ${UID} -g ${GID} -s /bin/bash buddy

# XDG_RUNTIME_DIR must belong to the session user. It lives outside /tmp, as
# Docker would create the parent of the Wayland socket mount as root otherwise.
RUN install -d -o buddy -g buddy -m 700 /run/buddy-runtime

# Only /state is persisted. Everything else in $HOME comes from the image, so
# a rebuild always delivers the current tool versions.
RUN mkdir -p /state && chown buddy:buddy /state

# Runtime configuration
COPY --chmod=755 welcome.sh /usr/local/bin/welcome.sh
COPY --chmod=755 entrypoint.sh /usr/local/bin/entrypoint.sh
COPY --chmod=755 mcp-setup.sh /usr/local/bin/mcp-setup.sh
COPY --chmod=755 dg-mcp-restart /usr/local/bin/dg-mcp-restart
RUN echo '/usr/local/bin/welcome.sh' >> /etc/bash.bashrc
WORKDIR /workspace

# The root build steps leave files behind that the session user can't write to.
RUN rm -rf /tmp/* /tmp/.[!.]*

USER buddy
ENV HOME=/home/buddy \
    PATH="/home/buddy/.local/bin:/home/buddy/.opencode/bin:/home/buddy/.dotnet/tools:${PATH}" \
    XDG_RUNTIME_DIR=/run/buddy-runtime \
    NPM_CONFIG_PREFIX=/home/buddy/.local

RUN curl -fsSL https://opencode.ai/v2/install | bash \
    && opencode --version

RUN curl -fsSL https://pi.dev/install.sh | bash \
    && pi --version

RUN curl -fsSL https://claude.ai/install.sh | bash \
    && claude --version

# Point the tools' login/session state into the persistent volume. Set after
# the installers ran, so they install into the image and not into /state. The
# version checks above already created some of these paths, so drop them first.
RUN rm -rf ~/.claude ~/.claude.json ~/.config/opencode ~/.local/share/opencode ~/.local/state/opencode \
    && mkdir -p ~/.config ~/.local/share ~/.local/state \
    && ln -s /state/claude ~/.claude \
    && ln -s /state/opencode/share ~/.local/share/opencode \
    && ln -s /state/opencode/state ~/.local/state/opencode \
    && ln -s /state/gh ~/.config/gh \
    && ln -s /state/gcloud ~/.config/gcloud \
    && ln -s /state/azure ~/.azure
ENV CLAUDE_CONFIG_DIR=/state/claude \
    OPENCODE_CONFIG_DIR=/state/opencode/config \
    OPENCODE_EXPERIMENTAL_DISABLE_COPY_ON_SELECT=true \
    PI_CODING_AGENT_DIR=/state/pi \
    DISABLE_AUTOUPDATER=1 \
    OPENCODE_DISABLE_AUTOUPDATE=true

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["/bin/bash"]
