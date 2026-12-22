#!/bin/bash

DOTNET_VERSION=$(command -v dotnet >/dev/null && dotnet --version || echo "n/a")

cat << EOF

  🤖 ═══════════════════════════════════════════════════════════ 🤖
  
   █████╗ ██╗    ██████╗ ██╗   ██╗██████╗ ██████╗ ██╗   ██╗
  ██╔══██╗██║    ██╔══██╗██║   ██║██╔══██╗██╔══██╗╚██╗ ██╔╝
  ███████║██║    ██████╔╝██║   ██║██║  ██║██║  ██║ ╚████╔╝
  ██╔══██║██║    ██╔══██╗██║   ██║██║  ██║██║  ██║  ╚██╔╝
  ██║  ██║██║    ██████╔╝╚██████╔╝██████╔╝██████╔╝   ██║
  ╚═╝  ╚═╝╚═╝    ╚═════╝  ╚═════╝ ╚═════╝ ╚═════╝    ╚═╝
  
   AI Agent Development Container
  
   📦  Installed SDKs: .NET $DOTNET_VERSION

   🔧  Installed CLIs - Ready to Use:
      • Claude CLI    → claude
      • OpenCode CLI  → opencode
      • Pi CLI        → pi
      • GitHub CLI    → gh
      • Google Cloud  → gcloud
      • Azure CLI     → az

  🤖 ═══════════════════════════════════════════════════════════ 🤖

EOF

if [ -z "${NuGetPackageSourceCredentials_galaxus_github:-}" ]; then
  echo "  ⚠  gh is not logged in: run 'gh auth login -s read:packages', then restart the container for NuGet access."
  echo
fi
if [ ! -f /state/gcloud/application_default_credentials.json ]; then
  echo "  ⚠  No Google login: run 'gcloud auth application-default login --no-launch-browser', then 'dg-mcp-restart' for the BigQuery tools."
  echo
fi
if [ ! -f /state/azure/msal_token_cache.json ]; then
  echo "  ⚠  No Azure login: run 'az login --use-device-code', then 'dg-mcp-restart' for the SQL tools."
  echo
fi
if ! git config user.email >/dev/null; then
  echo "  ⚠  No git identity: no host ~/.gitconfig was found."
  echo
fi
