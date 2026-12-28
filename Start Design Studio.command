#!/bin/sh
# Starts Design Studio and opens it in Chrome or Edge. Double-click it on a Mac; on Linux run it in a terminal.
# Close the window it runs in, or press Ctrl+C there, to stop it.
cd "$(dirname "$0")" || exit 1
for python in python3 python3.15 python3.14 python3.13 python3.12 python3.11 python3.10; do
  found=$(command -v "$python") || continue
  # Without Apple's developer tools a Mac's own python3 only asks to install them
  if [ "$found" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
  if "$python" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then exec "$python" studio.py --open; fi
done
echo
echo "Design Studio needs Python 3.10 or newer, and there is none here."
echo "Get it from https://www.python.org/downloads/ and start this file again."
printf 'Press Return to close. '
read -r _
exit 1
