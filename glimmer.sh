#!/usr/bin/env bash
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
if [[ ! -x "$here/.lab/swenv/bin/python" ]]; then
    echo "Run ./install.sh on the inference host first" >&2
    exit 1
fi
exec "$here/.lab/swenv/bin/python" "$here/glimmer.py" "$@"
