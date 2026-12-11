#!/usr/bin/env bash
# Gives Explainer Buddy the two GNOME permissions that make it work like a screen buddy:
#   1. take screenshots silently (no "share your screen" dialog every launch), and
#   2. know where your mouse is, so its cursor can follow yours (a tiny GNOME Shell extension).
# Undo with:  ./enable-screen-features.sh --undo
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
UUID="explainer-buddy@suhani2826.github.io"
EXT_DIR="$HOME/.local/share/gnome-shell/extensions/$UUID"
PERM=(org.freedesktop.impl.portal.PermissionStore /org/freedesktop/impl/portal/PermissionStore)

if [ "${1:-}" = "--undo" ]; then
  gdbus call --session --dest "${PERM[0]}" --object-path "${PERM[1]}" \
    --method org.freedesktop.impl.portal.PermissionStore.DeletePermission screenshot screenshot explainer-buddy >/dev/null || true
  gnome-extensions disable "$UUID" 2>/dev/null || true
  rm -rf "$EXT_DIR"
  echo "Removed: screenshot permission and the pointer extension."
  exit 0
fi

echo "1/2  Allowing Explainer Buddy to take screenshots without asking…"
/usr/bin/python3 "$DIR/desktop/screenshot.py" --grant

echo "2/2  Installing the mouse-position extension…"
mkdir -p "$EXT_DIR"
cp "$DIR/desktop/gnome-extension/$UUID/"* "$EXT_DIR/"
if gnome-extensions enable "$UUID" 2>/dev/null; then
  echo "     Enabled."
else
  # On Wayland, GNOME only notices new extensions after you log in again.
  gsettings set org.gnome.shell enabled-extensions \
    "$(gsettings get org.gnome.shell enabled-extensions | python3 -c "
import ast, sys
v = sys.stdin.read().strip(); v = v[3:] if v.startswith('@as') else v
l = ast.literal_eval(v) if v else []
print(str(l + ['$UUID']) if '$UUID' not in l else str(l))")"
  echo "     Installed. Log out and back in once so GNOME loads it."
fi
gsettings set org.gnome.shell disable-user-extensions false
echo "Done. Restart Explainer Buddy."
