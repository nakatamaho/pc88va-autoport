#!/usr/bin/env bash
set -euo pipefail
root=$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")
exec python3 -I "$root/tools/port.py" "$@"
