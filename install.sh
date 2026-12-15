#!/usr/bin/env bash
# Installs the agy-direct plugin into the Hermes user plugin directory.
# - No root, no sudo, no network access, no credential handling.
# - Copies files only; never edits Hermes core or your AGY login.
# - Existing ~/.hermes/plugins/agy-direct is moved to a timestamped backup first.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/agy-direct"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PLUGINS_DIR="$HERMES_HOME/plugins"
DEST="$PLUGINS_DIR/agy-direct"
MARKER=".agy-direct-bridge"

if [[ ! -f "$SRC_DIR/plugin.yaml" || ! -f "$SRC_DIR/__init__.py" ]]; then
  echo "error: $SRC_DIR is missing plugin.yaml or __init__.py" >&2
  exit 1
fi

if ! command -v agy >/dev/null 2>&1; then
  echo "warning: 'agy' is not on PATH. Install the Antigravity CLI and run 'agy login' before using /agy." >&2
fi

mkdir -p "$PLUGINS_DIR"

if [[ -e "$DEST" ]]; then
  backup="$DEST.bak.$(date +%Y%m%d%H%M%S)"
  mv "$DEST" "$backup"
  echo "Existing plugin moved to: $backup"
fi

mkdir -p "$DEST"
cp "$SRC_DIR/plugin.yaml" "$SRC_DIR/__init__.py" "$DEST/"
printf 'installed_by=install.sh\n' > "$DEST/$MARKER"
echo "Installed agy-direct to: $DEST"

if command -v hermes >/dev/null 2>&1; then
  if hermes plugins enable agy-direct; then
    echo "Enabled agy-direct in Hermes (plugins.enabled)."
  else
    echo "warning: could not enable automatically. Run: hermes plugins enable agy-direct" >&2
  fi
else
  echo "Hermes CLI not found on PATH. Enable the plugin with: hermes plugins enable agy-direct"
fi

echo "Next: add the settings from config/config.example.yaml to ~/.hermes/config.yaml, then restart the Hermes gateway."
