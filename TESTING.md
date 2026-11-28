# AirBridge validation and first-run checklist

## Verified in the build environment

- Python desktop sources compile successfully.
- Five local HTTPS integration tests pass:
  - Pairing, authentication, single-use codes, expiry and revocation.
  - Binary upload/download integrity, safe filenames and media byte ranges.
  - Clipboard events, media command allowlist and event cursors.
  - Empty files and request size limits.
  - Persisted trust, certificate identity, private-key permissions and fresh server session IDs.
- Qt desktop launches in offscreen mode; all five tabs render.
- GUI smoke checks pass: sharing a file, pairing a simulated phone, sending/receiving clipboard text, stopping sharing without deleting the file, and clean shutdown.
- Desktop preview visually inspected. The build environment has no working audio device; playback sound was not tested.
- Shell installers pass Bash syntax validation. The installer was not run against a real Kali desktop.

- Android debug APK compiled successfully with Gradle 8.9 / Android Gradle Plugin 8.7.3, JDK 17, SDK 35 and Build-Tools 35.0.0.
- Android lint completed successfully. The remaining warnings concern the deliberate QR-pinned certificate trust manager, legacy backup configuration, and English-only UI text. Backup is explicitly disabled and Android 12+ data extraction rules are supplied. The trust manager verifies the exact SHA-256 leaf certificate fingerprint and certificate validity; it does not accept arbitrary certificates.
- Android backup/device-transfer rules exclude app data, including pairing preferences.
- APK signature verification passed before packaging (APK Signature Scheme v2). The APK uses a development debug signature, not a production release key.

## Test on your Realme Android 12 and Kali PC

1. Install/start both apps and connect to the same Wi-Fi.
2. Check the PC address; scan its QR and approve pairing.
3. Share a small PC image, save it on Android, and compare it with the original.
4. Upload a small phone file and open it from the PC Received folder.
5. Send text both ways; check the explicit Copy buttons.
6. Share an H.264/AAC MP4 and an MP3. Play/seek on Android, then play on PC.
7. Check play/pause and volume from the opposite device.
8. Enable optional Android Media access and test controls with your usual music app.
9. Authorise wireless ADB separately, start a screen/audio cast, and test mouse control.
10. Revoke the phone on PC. Confirm subsequent file/command requests fail until re-pairing.
11. Close the desktop app. Confirm uploads remain in Received, then restart and re-share one.

## Not verified here

Physical phone installation/runtime; camera QR scanning; firmware-specific ADB authorisation; actual Wi-Fi discovery/firewall behaviour; device codecs; audible playback; screen capture and protected content; large real-world transfers; desktop integration on Kali's X11/Wayland session.

This is a development preview, not a claim of production certification or a completed physical-device test.
