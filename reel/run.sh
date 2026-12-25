#!/bin/sh
set -eu
cd "$(dirname "$0")"
uv run --no-project --python 3.13 --with bpy==5.2.6 python build.py "$@"
