#!/bin/sh
# run.sh FILM.py [options] [FRAME ...]
set -eu
cd "$(dirname "$0")"
film=${1:?ad.py, stack.py, ...}; shift
uv run --no-project --python 3.13 --with bpy==5.2.6 --with scikit-image python "$film" "$@"
