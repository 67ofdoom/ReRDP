#!/usr/bin/env bash
# ReRdp installer.   ./install.sh              install or update
#                    ./install.sh --uninstall  remove the app (sessions and accounts are kept)
#                    ./install.sh --check      only report what is missing
#                    ./install.sh --help
set -u
SHLVL=1
export SHLVL
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ "${EUID:-$(id -u)}" -ne 0 ]; then
  if [ "${RERDP_INSTALLER_ACTIVE:-0}" = 1 ]; then
    echo "The installer is not running as root (sudo did not elevate privileges)." >&2
    exit 1
  fi
  if command -v sudo >/dev/null 2>&1; then
    echo "The installer needs administrator rights, asking sudo..."
    # Straight into python: no second bash, so it can never re-execute itself.
    exec env RERDP_INSTALLER_ACTIVE=1 sudo -- python3 -u "$HERE/installer/tui.py" "$@"
  fi
  echo "Run this as root (or install sudo)."; exit 1
fi
if [ -x "$HERE/demo/rerdp-demo" ]; then
  export RERDP_DEMO_INSTALL=1
  echo "ReRDP Demo installer starting (${HERE##*/})..."
else
  echo "ReRDP installer starting (${HERE##*/})..."
fi
python3 -u "$HERE/installer/tui.py" "$@"
rc=$?
[ "$rc" -eq 0 ] || exit "$rc"
if [ -x "$HERE/demo/rerdp-demo" ] && [ -f "$HERE/demo/org.rerdp.ReRdpDemo.desktop" ]; then
  install -Dm 755 "$HERE/demo/rerdp-demo" /usr/local/bin/rerdp-demo
  install -Dm 644 "$HERE/demo/org.rerdp.ReRdpDemo.svg" /usr/share/icons/hicolor/scalable/apps/org.rerdp.ReRdpDemo.svg
  install -Dm 644 "$HERE/demo/org.rerdp.ReRdpDemo.desktop" /usr/share/applications/org.rerdp.ReRdpDemo.desktop
  update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
  gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
  echo "ReRDP Demo installed. Open 'ReRDP Demo' from the app menu."
fi
