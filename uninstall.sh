#!/usr/bin/env bash
# Removes the agy-direct plugin files installed by install.sh.
# - Deletes the plugin directory only if it carries this project's marker file.
# - Does not touch your AGY login, Hermes core, or other plugins.
# - Config entries under plugins.entries.agy-direct are removed only by 'hermes plugins remove'.
set -euo pipefail

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
DEST="$HERMES_HOME/plugins/agy-direct"
MARKER=".agy-direct-bridge"

if [[ ! -e "$DEST" ]]; then
  echo "Nothing to remove: $DEST does not exist."
  exit 0
fi

if [[ ! -f "$DEST/$MARKER" ]]; then
  echo "error: $DEST has no $MARKER file, so it was not installed by install.sh. Not removing it." >&2
  exit 1
fi

if command -v hermes >/dev/null 2>&1; then
  hermes plugins disable agy-direct || true
fi

rm -rf "$DEST"
echo "Removed $DEST."
echo "If you also want Hermes to drop its config entry, run: hermes plugins remove agy-direct"
