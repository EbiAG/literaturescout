#!/bin/sh
# Installs LiteratureScout on macOS or Linux: gets uv, syncs the backend (uv
# brings Python), makes sure the frontend is built, then hands over to the
# Python installer, which writes the config, the autostart entry and the
# launcher (an .app bundle on macOS, a .desktop entry on Linux).
#
#   ./install.sh                         # autostart at login + launcher
#   ./install.sh --start                 # and start it now
#   ./install.sh --no-autostart          # start it yourself from the launcher
#   ./install.sh --start --yes           # ask nothing: autostart on, launcher only
#   ./install.sh --folder ~/Notes/Research
#   ./install.sh --portable              # everything next to the program (one movable folder)
#   ./install.sh --port 14243            # another port than 14242 (later: `port` under [server] in the config file)
#   ./install.sh restart                 # after a change to the config file (the port, a path)
#   ./install.sh uninstall
#
# Every argument is passed through to `python -m literaturescout.install`
# (the subcommand defaults to `install`).
set -eu
repo="$(cd "$(dirname "$0")" && pwd)"

# 1. uv (installs Python itself)
if command -v uv >/dev/null 2>&1; then uv="$(command -v uv)"; else uv="$HOME/.local/bin/uv"; fi
if [ ! -x "$uv" ]; then
  echo "==> Installing uv (https://docs.astral.sh/uv/)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  uv="$HOME/.local/bin/uv"
fi
echo "    uv: $uv"

# 2. the backend environment (uv downloads Python 3.12 when needed)
echo "==> Backend: uv sync (the first install downloads about 60 MB and can take a few minutes)"
"$uv" sync --frozen --no-dev --project "$repo/backend"   # the app only; tests and linting are for development

# 3. the frontend: shipped in releases; built here only when npm is around
if [ ! -f "$repo/frontend/dist/index.html" ]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "frontend/dist is missing and npm is not installed. Download a release that ships the built frontend, or install Node.js and re-run." >&2
    exit 1
  fi
  echo "==> Frontend: npm ci && npm run build"
  (cd "$repo/frontend" && npm ci --no-audit --no-fund && npm run build)
fi

# 4. the installer proper
case "${1:-}" in
  install|uninstall|status|restart) sub="$1"; shift ;;
  *) sub="install" ;;
esac
exec "$uv" run --frozen --no-dev --project "$repo/backend" python -m literaturescout.install "$sub" "$@"
