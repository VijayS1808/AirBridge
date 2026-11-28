#!/usr/bin/env bash
set -euo pipefail
if [ "$(id -u)" = 0 ]; then echo 'Run as your normal desktop user, not root.'; exit 1; fi
source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
app_dir="$HOME/.local/share/airbridge"
command -v python3 >/dev/null || { echo 'Install Python 3 and python3-venv first.'; exit 1; }
for command in adb scrcpy; do
  command -v "$command" >/dev/null || { echo "Install $command first. See README.md."; exit 1; }
done
mkdir -p "$app_dir" "$HOME/.local/bin" "$HOME/.local/share/applications"
for file in app.py core.py relay.py screen.html requirements.txt README.md; do
  if [ "$source_dir" != "$app_dir" ]; then cp -- "$source_dir/$file" "$app_dir/$file"; fi
done
python3 -m venv "$app_dir/venv"
"$app_dir/venv/bin/python" -m pip install -r "$app_dir/requirements.txt"
printf '#!/usr/bin/env bash\nexec "%s/venv/bin/python" "%s/app.py" "$@"\n' "$app_dir" "$app_dir" > "$HOME/.local/bin/airbridge"
chmod +x "$HOME/.local/bin/airbridge"
cat > "$HOME/.local/share/applications/airbridge.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=AirBridge
Comment=Share between Android and Linux
Exec="$HOME/.local/bin/airbridge"
Icon=video-display
Terminal=false
Categories=Utility;RemoteAccess;
EOF
printf 'Installed. Open AirBridge from the applications menu, or run %s/.local/bin/airbridge\n' "$HOME"
