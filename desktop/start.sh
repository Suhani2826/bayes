#!/bin/sh
# Launch Explainer Buddy (used by the app-menu icon). Logs go to ../logs/.
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DIR/../logs"
exec "$DIR/node_modules/electron/dist/electron" --ozone-platform=x11 "$DIR" >>"$DIR/../logs/app.log" 2>&1
