#!/bin/bash
# Refresh notices using the exact selected-run interpreter; never resolve a new environment.
set -euo pipefail
if [[ "$#" -ne 1 ]]; then
    echo "Usage: $0 /path/to/measured-environment/bin/python" >&2
    exit 2
fi
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$1" "$SCRIPT_DIR/generate_licenses.py"
