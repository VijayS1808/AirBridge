# AirBridge for Linux — v0.1 preview

Share between an Android phone and Linux laptop on the same Wi-Fi.
This is a working implementation for local installation, not a hardware-certified release.
The uploaded scrapy-master.zip contains the unrelated Scrapy web crawler. No code from it is used.
AirBridge runs the separately installed open-source scrcpy and adb programs.

## Included

- Android → Linux mirroring, mouse/keyboard control and clipboard support through scrcpy.
- Android 11+ Wireless Debugging QR pairing, expiring after two minutes.
- Pairing code and manual IPv4:port connection fallbacks; USB devices also appear.
- One-click Start sharing for a connected phone; optional auto-start after QR pairing
  when ADB exposes the paired phone by its IPv4 address. With mDNS device names,
  select the phone and click Start to avoid sharing the wrong device.
- Phone audio (Android 11+, device/app restrictions apply), fullscreen and quality presets.
- MKV recording, PNG screenshots, files sent to the phone Download folder.
- Linux → Android screen/window viewing in a phone browser using a second QR code.
- Browser-mediated capture supports X11 and Wayland where a working screencast portal is installed.
- Explicit start/stop, connection logs, rotating viewer credentials, no cloud account.
- A normal-user installer and applications-menu launcher.

## Install on Kali / Debian / Ubuntu

Use your normal desktop account, not a root shell.

```bash
sudo apt update
sudo apt install adb scrcpy python3 python3-venv libxcb-cursor0
unzip AirBridge-Linux.zip
cd AirBridge
bash install.sh
```

Open **AirBridge** from your applications menu, or:

```bash
~/.local/bin/airbridge
```

Requires Python 3.10+, current Android platform-tools with `adb pair`, and scrcpy 2.0+
(3.x or newer preferred). Some older distribution packages are too old; check
`adb version` and `scrcpy --version`. Obtain newer releases from the official sources below.
The installer requires internet for Python dependencies. It is a shell installer,
not a standalone .deb/AppImage. On other distributions install the equivalent
system packages, then run install.sh. Do not run pip with sudo.

## Phone → laptop: first setup

1. Connect both devices to the same private Wi-Fi. Guest Wi-Fi with client isolation will not work.
2. On Android 11 or newer, enable Developer options (tap Build number seven times).
3. Open Developer options → Wireless debugging and enable it. Approve the network prompt.
4. In AirBridge, click **Generate pairing QR**.
5. On the phone choose **Pair device with QR code**, and scan the laptop QR.
   The normal camera app is NOT the scanner for this QR.
6. Wait for the phone in the device list, select it, and click **Start sharing**.
7. Later, enable Wireless debugging, open AirBridge and click Start sharing.

If QR discovery fails: use **Pair with code**, entering the IP:port and six-digit code
from the phone's pairing dialog. Then use **Connect by IP** with the separate IP:port
on the MAIN Wireless debugging page. Pairing and connection ports are different.
They can change after Wi-Fi reconnects. A successful pair does not always auto-connect.

USB fallback: connect a data cable, enable USB debugging, unlock the phone, approve
its trust prompt, and Refresh phones. Only authorized devices are listed.

## Mirroring controls

Set options before starting. Stop and restart to change them.
Recording prompts for a file; use Stop to finalize the recording.
Screenshot prompts for a PNG path. Send file copies to /sdcard/Download/.
In the scrcpy window: Alt+F fullscreen, Alt+H Home, Alt+B Back, Alt+V paste.
Clipboard behavior and protected screen/audio capture follow scrcpy and Android restrictions.
For Android 11 audio, unlock the phone when starting. If capture fails, uncheck Phone audio.
AirBridge Stop stops its mirror process, not the shared adb daemon or the phone's stored trust.
To revoke access, forget the workstation under Wireless debugging → Paired devices.

## Laptop → phone

1. Open the Laptop → Phone tab. Verify the shown IP is your laptop's Wi-Fi IPv4 address.
2. Click Start laptop sharing. A localhost page opens in your laptop browser.
3. Click Choose screen & share and approve a screen/window in the browser picker.
4. Scan the viewer QR using the phone's NORMAL camera and open the link.
5. Tap Connect on the phone. Keep both browser pages open.
6. Stop using the browser Stop button or AirBridge Stop laptop sharing.
   Browser heartbeat detects server shutdown or network loss and ends capture within
   roughly four seconds in an active tab; browser timer throttling may delay this.
   The browser's own stop-sharing control always ends capture directly.

One viewer per session. Restart laptop sharing to issue a new QR for reconnection.
It is view-only: no laptop audio, file upload, clipboard, or remote laptop control.
Use Chrome/Chromium or Firefox with WebRTC. On Wayland install/configure your desktop's
xdg-desktop-portal backend (for example the appropriate KDE, GNOME, or Hyprland backend).
No screen capture bypass is implemented. A missing portal can cause a failed screen picker.

## Network and security

Phone mirroring uses authenticated Wireless Debugging TLS (or local USB).
Laptop viewer signaling uses HTTP on a random TCP port printed in the app log.
The viewer URL has a random bearer token; anybody with it can join the single-viewer session.
WebRTC encrypts media, but HTTP signaling is NOT protected from an active network attacker.
Use only trusted private Wi-Fi; do not expose ports to the internet or use port forwarding.
Localhost-only host authorization is separate from the viewer token.
No remote command execution, filesystem browser, or automatic port opening is offered.
Firewall rules must allow the displayed TCP port and WebRTC LAN UDP traffic;
QR pairing also needs mDNS UDP 5353. Do not disable the whole firewall.
There is no STUN/TURN relay; this version is same-LAN only.

## Troubleshooting

- No devices: unlock phone, enable debugging, approve USB/network trust, Refresh.
- Pairing fails: generate another QR or use the code fallback; check Wi-Fi/AP isolation.
- Black/blocked content: banking/DRM/protected apps may intentionally prevent capture.
- Slow mirroring: choose Fast Wi-Fi and use a strong 5 GHz connection.
- Linux viewer fails: verify laptop IP, LAN firewall, browser WebRTC and Wayland portal.
- Qt xcb plugin error: install libxcb-cursor0 and your distribution's Qt/XCB runtime libraries.
- Recording is empty: check scrcpy log, available disk space, and whether capture started.

## Development and validation

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python app.py
```

Validated during packaging: 8 automated tests (endpoint validation, QR format,
device filtering, argument construction, server authorization/roles, signaling exchange,
reset, malformed SDP rejection and token rotation), offscreen Qt startup/close,
Python compilation, shell syntax and JavaScript syntax.
Not validated here: physical phone pairing, live ADB/scrcpy, real WebRTC playback,
Wayland portals, audio, recording or distribution installation. Test these on your devices.

## Files

app.py: Qt desktop UI and subprocess lifecycle.
core.py: testable pairing/argument helpers.
relay.py: small LAN signaling server.
screen.html: browser capture/viewer using WebRTC.
install.sh: normal-user install and launcher.
tests/: automated tests.

## Official references

- https://github.com/Genymobile/scrcpy
- https://github.com/Genymobile/scrcpy/blob/master/doc/connection.md
- https://developer.android.com/tools/adb
- https://android.googlesource.com/platform/packages/modules/adb/+/HEAD/docs/dev/adb_wifi.md

Independent project; not affiliated with scrcpy, Google or Scrapy.
Third-party dependencies retain their own licenses and are installed separately.
