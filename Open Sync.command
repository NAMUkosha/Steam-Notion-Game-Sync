#!/bin/bash
cd -- "$(dirname -- "$0")" || exit 1

PYTHON=""
for candidate in .venv/bin/python python3 python3.13 python3.12 python3.11; do
    if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    echo "Python 3.11 or newer is required. Install it from https://www.python.org/downloads/."
    read -r -p "Press Return to close…"
    exit 1
fi
"$PYTHON" scripts/launch_web.py
result=$?
if [ "$result" -ne 0 ]; then
    echo "Sync could not start. See the message above."
    read -r -p "Press Return to close…"
fi
exit "$result"
