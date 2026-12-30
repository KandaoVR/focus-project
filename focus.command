#!/bin/sh
# Double-click me on a Mac. focus.bat is the same for Windows.
cd "$(dirname "$0")" || exit 1
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
command -v uv >/dev/null || { echo "Install uv first: https://docs.astral.sh/uv"; exit 1; }
exec uv run --all-extras python -m focus "$@"
