#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ $EUID -eq 0 ]]; then
  echo 'Run this installer as your normal desktop user, without sudo.' >&2
  exit 1
fi
sudo apt update
sudo apt install -y python3-venv python3-pip adb scrcpy playerctl libxcb-cursor0 libxcb-xinerama0 libegl1 libopengl0 libxkbcommon-x11-0 fonts-noto-color-emoji
python3 -m venv .venv
.venv/bin/python -m pip install -r desktop/requirements.txt
chmod +x run.sh
.venv/bin/python - <<'PY'
from pathlib import Path
import os
root=Path.cwd()
apps=Path.home()/'.local/share/applications'
apps.mkdir(parents=True,exist_ok=True)
# Desktop Entry quoted argument escaping, including literal percent field codes.
exe=str(root/'run.sh').replace('\\','\\\\').replace('"','\\"').replace('`','\\`').replace('$','\\$').replace('%','%%')
(apps/'airbridge.desktop').write_text('[Desktop Entry]\nType=Application\nName=AirBridge\nComment=Connect your Linux PC and Android phone\nExec="'+exe+'"\nIcon=network-wireless\nTerminal=false\nCategories=Network;AudioVideo;\n')
PY
echo 'Installed. Open AirBridge from your application menu or run ./run.sh'
