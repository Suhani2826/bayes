#!/usr/bin/env bash
# Explainer Buddy installer for Ubuntu/Debian (GNOME). Safe to run again.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
say()  { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m  %s\n' "$*"; }
ask()  { local a; read -r -p "$1 [y/N] " a || true; [[ "$a" =~ ^[Yy] ]]; }

# 1. System packages ---------------------------------------------------------------
say "Checking system packages"
need=()
for pkg in python3-venv python3-dev build-essential pkg-config libcairo2-dev libpango1.0-dev ffmpeg \
           texlive texlive-latex-extra dvisvgm bubblewrap espeak-ng nodejs npm; do
  dpkg -s "$pkg" >/dev/null 2>&1 || need+=("$pkg")
done
# Node/npm may come from nvm or nodesource instead of apt
if command -v node >/dev/null && command -v npm >/dev/null; then
  need=("${need[@]/nodejs}"); need=("${need[@]/npm}")
fi
need=($(printf '%s\n' "${need[@]}" | grep -v '^$' || true))
if ((${#need[@]})); then
  warn "Missing: ${need[*]}"
  if ask "Install them now with sudo apt?"; then
    sudo apt update && sudo apt install -y "${need[@]}"
  else
    echo "Install them with:  sudo apt install -y ${need[*]}"; exit 1
  fi
fi

# 2. Python environment ------------------------------------------------------------
say "Setting up Python packages (a few minutes the first time)"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

# 3. Narration voice -----------------------------------------------------------------
VOICE=en_US-lessac-medium
mkdir -p models/piper
if [ ! -s "models/piper/$VOICE.onnx" ]; then
  say "Downloading the narration voice (~60 MB)"
  base="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/$VOICE"
  curl -fL --retry 10 -C - -o "models/piper/$VOICE.onnx.json" "$base.onnx.json"
  until curl -fL --retry 10 --speed-limit 1000 --speed-time 30 -C - -o "models/piper/$VOICE.onnx" "$base.onnx"; do
    warn "Download interrupted, resuming…"; sleep 2
  done
fi

# 4. Desktop app ---------------------------------------------------------------------
say "Installing the desktop app (Electron)"
(cd desktop && npm install --no-audit --no-fund)
chmod +x desktop/start.sh desktop/toggle.sh

# 5. Settings + free API key --------------------------------------------------------
[ -f .env ] || cp .env.example .env
if ! grep -q '^GEMINI_API_KEY=.\+' .env; then
  say "You need a free Google Gemini API key: https://aistudio.google.com/apikey"
  read -r -p "Paste it here (or press Enter to add it to .env later): " key || true
  if [ -n "${key:-}" ]; then
    sed -i "s|^GEMINI_API_KEY=.*|GEMINI_API_KEY=$key|" .env
  fi
fi

# 6. App menu entry ------------------------------------------------------------------
say "Adding Explainer Buddy to your app menu"
mkdir -p ~/.local/share/applications
cat > ~/.local/share/applications/explainer-buddy.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Explainer Buddy
GenericName=Video Tutor
Comment=Ask any question and get an animated video that explains it
Exec=$DIR/desktop/start.sh
Icon=$DIR/desktop/icon.png
Terminal=false
Categories=Education;
Keywords=learn;tutor;video;math;science;homework;
StartupWMClass=explainer-buddy
EOF
update-desktop-database ~/.local/share/applications 2>/dev/null || true

# 7. Sandbox permission (Ubuntu 24.04+) ---------------------------------------------
# Ubuntu blocks the sandbox Electron needs unless the app has an AppArmor profile.
if [ "$(sysctl -n kernel.apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)" = "1" ] \
   && [ ! -f /etc/apparmor.d/explainer-buddy ]; then
  say "Ubuntu needs a small AppArmor profile so the app can start from the menu"
  if ask "Add it now (needs sudo)?"; then
    sudo tee /etc/apparmor.d/explainer-buddy >/dev/null <<EOF
abi <abi/4.0>,
include <tunables/global>
profile explainer-buddy $DIR/desktop/node_modules/electron/dist/electron flags=(unconfined) {
  userns,
  include if exists <local/explainer-buddy>
}
EOF
    sudo apparmor_parser -r /etc/apparmor.d/explainer-buddy
  else
    warn "Skipped. The app may not open from the menu until you run this installer again and say yes."
  fi
fi

# 8. Keyboard shortcut (GNOME) ------------------------------------------------------
if command -v gsettings >/dev/null && ask "Use Ctrl+Shift+Space to ask a question from anywhere (GNOME shortcut)?"; then
  schema=org.gnome.settings-daemon.plugins.media-keys
  path=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/explainer-buddy/
  current=$(gsettings get $schema custom-keybindings)
  if [[ "$current" != *"$path"* ]]; then
    if [[ "$current" == "@as []" || "$current" == "[]" ]]; then new="['$path']"; else new="${current%]}, '$path']"; fi
    gsettings set $schema custom-keybindings "$new"
  fi
  gsettings set $schema.custom-keybinding:$path name 'Explainer Buddy: ask a question'
  gsettings set $schema.custom-keybinding:$path command "$DIR/desktop/toggle.sh"
  gsettings set $schema.custom-keybinding:$path binding '<Control><Shift>space'
fi

# 9. Screen-buddy permissions (GNOME) --------------------------------------------
if command -v gnome-extensions >/dev/null; then
  say "Optional: let the buddy see your screen without asking each launch, and follow your mouse"
  echo "    (stores a screenshot permission for this app and installs a tiny GNOME extension; undo: ./enable-screen-features.sh --undo)"
  if ask "Enable these?"; then ./enable-screen-features.sh; fi
fi

say "Done! Open \"Explainer Buddy\" from your app menu."
grep -q '^GEMINI_API_KEY=.\+' .env || warn "Remember to put your Gemini API key in $DIR/.env first."
