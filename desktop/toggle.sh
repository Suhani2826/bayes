#!/bin/sh
# Start/stop listening in the running Explainer Buddy (bind this to a keyboard shortcut).
# If the buddy isn't running yet, this starts it.
DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$DIR/node_modules/electron/dist/electron" "$DIR" --toggle >/dev/null 2>&1
