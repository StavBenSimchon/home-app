#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
  echo "usage: $0 RENDERED_MANIFEST" >&2
  exit 2
fi

file=$1
if [ ! -f "$file" ]; then
  echo "manifest not found: $file" >&2
  exit 2
fi

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
command -v python3 >/dev/null 2>&1 || {
  echo "python3 is required for private-preview validation" >&2
  exit 2
}

exec python3 "$SCRIPT_DIR/assert-private-preview.py" "$file"
